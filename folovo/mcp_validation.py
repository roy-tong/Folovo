"""Schema-driven MCP parameter validation for Folovo (F-MCP-02, F-MCP-03).

`TOOLS[*].inputSchema` (including conditional `allOf`/`if`/`then` rules) is the
single source of truth: `apply_schema_contracts` attaches branch conditions and
`validate_tool_input` evaluates the exact same schema document. Unknown RPC
methods use -32601 in `mcp.py`; parameter errors surface as -32602 with field,
expected type and missing fields, never bare KeyError/TypeError strings.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

TYPE_MAP = {
    "string": str,
    "object": dict,
    "array": list,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
}

PROJECTLESS_EXPORT_FORMATS = ["direct_deliver", "storyboard_handoff", "studio_catalog", "studio_directions", "studio"]
PROJECTLESS_DELIVERY_ACTIONS = ["false-ready", "measure", "pdf-check", "audit", "diff"]
PROJECTLESS_RESEARCH_ACTIONS = ["sweep", "sources", "history", "trend", "read_run"]


def _not_props(props: Dict[str, Any], req: List[str]) -> Dict[str, Any]:
    return {"not": {"required": req, "properties": props}}


def apply_schema_contracts(tools: List[Dict[str, Any]]) -> None:
    """Inject conditional branch `allOf` rules into TOOLS inputSchema (idempotent)."""
    for t in tools:
        name = t.get("name")
        sch = t.setdefault("inputSchema", {"type": "object", "properties": {}})
        if not t.get("_branch_schema_applied"):
            if name == "folovo_export":
                sch["required"] = []
                sch["allOf"] = [
                    {"if": _not_props({"format": {"enum": PROJECTLESS_EXPORT_FORMATS}}, ["format"]),
                     "then": {"required": ["project"]}},
                ]
            elif name == "folovo_status":
                sch["required"] = []
                sch["allOf"] = [
                    {"if": _not_props({"action": {"const": "delivery"}}, ["action"]),
                     "then": {"required": ["project"]}},
                    {"if": {"properties": {"action": {"const": "delivery"}}, "required": ["action"],
                            "not": {"required": ["delivery_action"], "properties": {"delivery_action": {"enum": PROJECTLESS_DELIVERY_ACTIONS}}}},
                     "then": {"required": ["project"]}},
                ]
            elif name == "folovo_context":
                sch["required"] = []
                sch["allOf"] = [
                    {"if": {"not": {"anyOf": [
                        {"required": ["action"], "properties": {"action": {"const": "import_askovo_reasoning"}}},
                        {"required": ["askovo_reasoning"]},
                    ]}},
                     "then": {"required": ["project"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"const": "import_askovo_reasoning"}}},
                     "then": {"anyOf": [{"required": ["askovo_reasoning"]}, {"required": ["file"]}, {"required": ["source"]}]}},
                ]
            elif name == "folovo_draft":
                sch["required"] = []
                sch["allOf"] = [
                    {"if": _not_props({"action": {"const": "direct_deliver"}}, ["action"]),
                     "then": {"required": ["project"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"const": "answer"}}},
                     "then": {"required": ["question_id", "value"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"const": "select_topic"}}},
                     "then": {"required": ["topic_id"]}},
                ]
            elif name == "folovo_editorial_memory":
                sch["allOf"] = [
                    {"if": {"required": ["action"], "properties": {"action": {"const": "rollback"}}},
                     "then": {"required": ["event_id"]}},
                ]
            elif name == "folovo_research":
                sch["required"] = []
                sch["allOf"] = [
                    {"if": {"not": {"required": ["action"], "properties": {"action": {"enum": PROJECTLESS_RESEARCH_ACTIONS}}}},
                     "then": {"required": ["project"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"enum": ["sweep", "trend"]}}},
                     "then": {"required": ["query"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"const": "read_run"}}},
                     "then": {"required": ["run_dir"]}},
                    {"if": {"required": ["action"], "properties": {"action": {"const": "add_sources"}}},
                     "then": {"required": ["urls"]}},
                ]
            t["_branch_schema_applied"] = True


def _check_type(value: Any, jtype: Any) -> bool:
    if jtype is None:
        return True
    types = jtype if isinstance(jtype, list) else [jtype]
    for t in types:
        py = TYPE_MAP.get(t)
        if py is None:
            return True
        if t in ("integer", "number") and isinstance(value, bool):
            continue
        if isinstance(value, py):
            return True
    return False


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _matches(schema: Dict[str, Any], value: Any) -> bool:
    return _first_error(schema, value, "arguments") is None


def _first_error(schema: Dict[str, Any], value: Any, path: str) -> Optional[Dict[str, Any]]:
    if not isinstance(schema, dict) or not schema:
        return None
    if "if" in schema:
        branch = schema.get("then") if _matches(schema["if"], value) else schema.get("else")
        if isinstance(branch, dict):
            err = _first_error(branch, value, path)
            if err is not None:
                return err
    if "not" in schema and _matches(schema["not"], value):
        return {"field": path, "message": f"{path} 命中被排除的参数分支"}
    for sub in schema.get("allOf") or []:
        err = _first_error(sub, value, path)
        if err is not None:
            return err
    if schema.get("anyOf"):
        if not any(_matches(sub, value) for sub in schema["anyOf"]):
            for sub in schema["anyOf"]:
                req = sub.get("required") or []
                if req:
                    return {
                        "field": f"{path}.{req[0]}",
                        "missing": [f"{path}.{k}" for k in req],
                        "message": f"{path} 需满足分支必填条件（如 {', '.join(req)} 等之一）",
                    }
            return {"field": path, "message": f"{path} 不满足任一允许的参数分支"}

    if "const" in schema and value != schema["const"]:
        return {"field": path, "expected": schema["const"], "message": f"{path} 取值须为 {schema['const']!r}"}
    if schema.get("enum") and value not in schema["enum"]:
        return {"field": path, "allowed": schema["enum"], "message": f"{path} 取值 {value!r} 不在允许枚举中"}
    if schema.get("type") is not None and value is not None and not _check_type(value, schema.get("type")):
        return {"field": path, "expected": schema.get("type"), "message": f"{path} 参数类型应为 {schema.get('type')}"}

    if not isinstance(value, dict):
        return None

    missing = [k for k in (schema.get("required") or []) if _is_blank(value.get(k))]
    if missing:
        props = schema.get("properties") or {}
        first = missing[0]
        return {
            "field": f"{path}.{first}",
            "missing": [f"{path}.{m}" for m in missing],
            "expected": (props.get(first) or {}).get("type"),
            "message": "missing required parameter(s): " + ", ".join(missing),
        }

    props = schema.get("properties") or {}
    for key, spec in props.items():
        if key not in value or value[key] is None or not isinstance(spec, dict):
            continue
        sub_err = _first_error(spec, value[key], f"{path}.{key}")
        if sub_err is not None:
            return sub_err
    return None


class FolovoParamError(Exception):
    def __init__(self, message: str, field: str, *, expected: Any = None, allowed: Any = None, missing: Optional[List[str]] = None):
        super().__init__(message)
        self.field = field
        self.expected = expected
        self.allowed = allowed
        self.missing = list(missing or [])

    def to_data(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"field": self.field}
        if self.expected is not None:
            data["expected"] = self.expected
        if self.allowed is not None:
            data["allowed"] = self.allowed
        if self.missing:
            data["missing"] = self.missing
        return data


def validate_tool_input(name: str, arguments: Any, tools) -> Dict[str, Any]:
    schema = next((t.get("inputSchema") or {} for t in tools if t.get("name") == name), None)
    if schema is None:
        return arguments if isinstance(arguments, dict) else {}
    if not isinstance(arguments, dict):
        raise FolovoParamError("arguments must be a JSON object", "arguments", expected="object")

    err = _first_error(schema, arguments, "arguments")
    if err is not None:
        raise FolovoParamError(
            err.get("message") or "parameter validation failed",
            err.get("field") or "arguments",
            expected=err.get("expected"),
            allowed=err.get("allowed"),
            missing=err.get("missing"),
        )
    if name == "folovo_context" and "askovo_reasoning" in arguments and arguments.get("askovo_reasoning") is None:
        raise FolovoParamError("askovo_reasoning cannot be null", "arguments.askovo_reasoning")
    return arguments


def error_reply(exc: Exception, request_id: Any, tool_result, respond) -> None:
    """Never expose bare KeyError/TypeError strings; map schema errors to -32602."""
    if isinstance(exc, FolovoParamError):
        respond(request_id, error={"code": -32602, "message": str(exc), "data": exc.to_data()})
        return
    if isinstance(exc, KeyError):
        key = str(exc.args[0]) if exc.args else ""
        body = {
            "error": "InvalidParameterOrReference",
            "field": key,
            "message": "缺少参数或未找到项目/记录引用：%s" % key,
        }
        respond(request_id, tool_result(json.dumps(body, ensure_ascii=False), is_error=True))
        return
    if isinstance(exc, TypeError):
        body = {
            "error": "InvalidParameterType",
            "message": "参数类型与工具 inputSchema 声明不符；请检查 project（字符串）、context（对象）等字段类型。",
        }
        respond(request_id, tool_result(json.dumps(body, ensure_ascii=False), is_error=True))
        return
    respond(request_id, tool_result(json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False), is_error=True))
