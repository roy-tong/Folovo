"""Accept bounded host context operations and invalidate stale outputs."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Tuple

from .normalize import iso, now_utc

LEGACY_SCHEMA = "folovo.host-context/1"
SCHEMA = "folovo.host-context/2"
TOP_LEVEL = {"schema", "title", "seed_type", "primary_platform", "audience", "language",
             "notes", "urls", "constraints", "product", "source"}
SCALAR_KEYS = ("title", "seed_type", "primary_platform", "audience", "language", "notes")
CONSTRAINT_KEYS = {"length", "format", "angle_hint", "tone", "forbidden", "marketing", "cta",
                   "editorial_risk", "disclosure_level", "risk_posture", "verbosity",
                   "redline", "visual_assets"}
LIST_CONSTRAINT_KEYS = {"forbidden", "redline", "visual_assets"}
DISCLOSURE_LEVELS = ("internal", "board", "external_pre_nda", "public")
RISK_POSTURES = ("constructive", "balanced", "audit")
VERBOSITIES = ("executive_concise", "standard", "deep")
PRODUCT_KEYS = {"name", "description", "url", "category", "stage", "audience"}
SOURCE_KEYS = {"host", "model", "session", "task_id"}
OBJECT_KEYS = {"constraints": CONSTRAINT_KEYS, "product": PRODUCT_KEYS, "source": SOURCE_KEYS}
OPERATIONS = {"patch", "replace", "remove"}
_MISSING = object()


def _bounded_object(value: Any, allowed: set, label: str) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("host context %s must be an object" % label)
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError("unsupported host context %s fields: %s" % (label, ", ".join(unknown)))
    out = {}
    for key, item in value.items():
        if key == "editorial_risk" and item not in ("standard", "elevated", "high"):
            raise ValueError("editorial_risk must be standard, elevated or high")
        if key == "disclosure_level" and item not in DISCLOSURE_LEVELS:
            raise ValueError("disclosure_level must be %s" % ", ".join(DISCLOSURE_LEVELS))
        if key == "risk_posture" and item not in RISK_POSTURES:
            raise ValueError("risk_posture must be %s" % ", ".join(RISK_POSTURES))
        if key == "verbosity" and item not in VERBOSITIES:
            raise ValueError("verbosity must be %s" % ", ".join(VERBOSITIES))
        if isinstance(item, (dict, list)) and key not in LIST_CONSTRAINT_KEYS:
            raise ValueError("unsupported nested host context field: %s.%s" % (label, key))
        out[str(key)] = item
    return out


def _strings(value: Dict[str, Any]) -> Dict[str, str]:
    return {key: str(item).strip() for key, item in value.items() if item is not None}


def _urls(value: Any) -> List[str]:
    if not isinstance(value, list):
        raise ValueError("host context urls must be an array")
    return [str(url).strip() for url in value if str(url).strip()]


def _normalize_legacy(payload: Dict[str, Any]) -> Dict[str, Any]:
    unknown = sorted(set(payload) - TOP_LEVEL)
    if unknown:
        raise ValueError("unsupported host context fields: %s" % ", ".join(unknown))
    out: Dict[str, Any] = {"schema": LEGACY_SCHEMA}
    for key in SCALAR_KEYS:
        value = payload.get(key)
        if value is not None:
            out[key] = str(value).strip()
    out["urls"] = _urls(payload.get("urls") or [])
    out["constraints"] = _bounded_object(payload.get("constraints"), CONSTRAINT_KEYS, "constraints")
    out["product"] = _strings(_bounded_object(payload.get("product"), PRODUCT_KEYS, "product"))
    out["source"] = _strings(_bounded_object(payload.get("source"), SOURCE_KEYS, "source"))
    return out


def _path_parts(path: Any) -> Tuple[str, str]:
    if not isinstance(path, str) or not path.startswith("/") or path.endswith("/"):
        raise ValueError("unsupported host context path: %s" % path)
    parts = path[1:].split("/")
    if len(parts) > 2 or any(not part or part in ("~", "..") for part in parts):
        raise ValueError("unsupported host context path: %s" % path)
    root = parts[0]
    key = parts[1] if len(parts) == 2 else ""
    if root not in set(SCALAR_KEYS) | {"urls"} | set(OBJECT_KEYS):
        raise ValueError("unsupported host context path: %s" % path)
    if key and (root not in OBJECT_KEYS or key not in OBJECT_KEYS[root]):
        raise ValueError("unsupported host context path: %s" % path)
    if root in SCALAR_KEYS or root == "urls":
        if key:
            raise ValueError("unsupported host context path: %s" % path)
    return root, key


def _operation_value(root: str, key: str, value: Any) -> Any:
    if key:
        if root == "constraints":
            return _bounded_object({key: value}, CONSTRAINT_KEYS, "constraints")[key]
        return _strings({key: value})[key]
    if root in SCALAR_KEYS:
        return "" if value is None else str(value).strip()
    if root == "urls":
        return _urls(value)
    normalized = _bounded_object(value, OBJECT_KEYS[root], root)
    return normalized if root == "constraints" else _strings(normalized)


def _normalize_v2(payload: Dict[str, Any]) -> Dict[str, Any]:
    unknown = sorted(set(payload) - {"schema", "operations", "source"})
    if unknown:
        raise ValueError("unsupported host context fields: %s" % ", ".join(unknown))
    operations = payload.get("operations")
    if not isinstance(operations, list):
        raise ValueError("host context operations must be an array")
    normalized = []
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError("host context operation must be an object")
        op = operation.get("op")
        if op not in OPERATIONS:
            raise ValueError("unsupported host context operation: %s" % op)
        unknown_operation = sorted(set(operation) - {"op", "path", "value"})
        if unknown_operation:
            raise ValueError("unsupported host context operation fields: %s" %
                             ", ".join(unknown_operation))
        root, key = _path_parts(operation.get("path"))
        item = {"op": op, "path": "/" + root + (("/" + key) if key else "")}
        if op != "remove":
            if "value" not in operation:
                raise ValueError("host context %s requires value" % op)
            value = _operation_value(root, key, operation["value"])
            if op == "patch" and root in OBJECT_KEYS and not key and not isinstance(value, dict):
                raise ValueError("host context patch target must be an object")
            item["value"] = value
        normalized.append(item)
    out: Dict[str, Any] = {"schema": SCHEMA, "operations": normalized}
    if "source" in payload:
        out["source"] = _strings(_bounded_object(payload["source"], SOURCE_KEYS, "source"))
    return out


def normalize(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("host context must be an object")
    schema = payload.get("schema") or LEGACY_SCHEMA
    if schema == LEGACY_SCHEMA:
        return _normalize_legacy(payload)
    if schema == SCHEMA:
        return _normalize_v2(payload)
    raise ValueError("host context schema must be %s or %s" % (LEGACY_SCHEMA, SCHEMA))


def _current_context(project: Dict[str, Any], schema: str) -> Dict[str, Any]:
    seed = project.get("seed") or {}
    previous = project.get("host_context") or {}
    raw = {key: project.get(key, "") for key in SCALAR_KEYS if key != "notes"}
    raw.update({
        "notes": seed.get("notes", ""),
        "urls": list(seed.get("urls") or []),
        "constraints": copy.deepcopy(project.get("constraints") or {}),
        "product": copy.deepcopy(project.get("product") or {}),
        "source": copy.deepcopy(previous.get("source") or {}),
    })
    context = _normalize_legacy(raw)
    context["schema"] = schema
    return context


def _apply_operation(context: Dict[str, Any], operation: Dict[str, Any]) -> None:
    root, key = _path_parts(operation["path"])
    op = operation["op"]
    if op == "remove":
        target = context.get(root)
        if key and isinstance(target, dict):
            target.pop(key, None)
        elif not key:
            if root == "urls":
                context[root] = []
            else:
                context.pop(root, None)
        return
    value = copy.deepcopy(operation["value"])
    if op == "patch" and root in OBJECT_KEYS and not key:
        target = context.setdefault(root, {})
        target.update(value)
    elif key:
        context.setdefault(root, {})[key] = value
    else:
        context[root] = value


def _legacy_context(project: Dict[str, Any], payload: Dict[str, Any],
                    normalized: Dict[str, Any]) -> Dict[str, Any]:
    context = _current_context(project, LEGACY_SCHEMA)
    for key in SCALAR_KEYS:
        if key in payload and normalized.get(key):
            context[key] = normalized[key]
    if normalized["urls"]:
        context["urls"] = sorted(set(context.get("urls") or []) | set(normalized["urls"]))
    for key in OBJECT_KEYS:
        if key in payload:
            context.setdefault(key, {}).update(copy.deepcopy(normalized[key]))
    return context


def _changed_paths(before: Dict[str, Any], after: Dict[str, Any], prefix: str = "") -> List[str]:
    changed = []
    for key in sorted(set(before) | set(after)):
        if key == "schema":
            continue
        path = prefix + "/" + key
        old = before.get(key, _MISSING)
        new = after.get(key, _MISSING)
        if isinstance(old, dict) and isinstance(new, dict):
            changed.extend(_changed_paths(old, new, path))
        elif old != new:
            changed.append(path)
    return changed


def _affected(project: Dict[str, Any], changed: List[str], changed_paths: List[str]) -> List[str]:
    from .projects import project_dir
    root = project_dir(project["id"])
    affected = []
    regenerate_topics = any(key in changed for key in
                            ("audience", "language", "title", "seed_type", "notes", "urls", "product")) or \
        any(path in changed_paths for path in ("/constraints/format", "/constraints/angle_hint",
                                               "/constraints/editorial_risk"))
    regenerate_outlines = regenerate_topics or any(
        path in changed_paths for path in (
            "/constraints/length", "/constraints/disclosure_level",
            "/constraints/risk_posture", "/constraints/verbosity",
        )
    )
    if regenerate_topics:
        affected.append("topics.json")
    if regenerate_outlines:
        affected.extend(str(path.relative_to(root)) for path in sorted((root / "outlines").glob("*.json")))
    affected.extend(str(path.relative_to(root)) for path in sorted((root / "drafts").glob("*.json")))
    affected.extend(str(path.relative_to(root)) for path in sorted((root / "reviews").glob("*.json")))
    return [name for name in affected if (root / name).is_file()]


def _invalidate(project: Dict[str, Any], affected: List[str], changed: List[str],
                changed_paths: List[str]) -> None:
    from .projects import project_dir, read_json, write_json
    project_id = project["id"]
    for name in affected:
        value = read_json(project_id, name, None)
        rows = value if isinstance(value, list) else [value]
        for item in rows:
            if not isinstance(item, dict):
                continue
            item["status"] = "invalidated"
            item["invalidated_reason"] = "host_context_changed"
            item["invalidated_by"] = list(changed)
            item.pop("approved_review", None)
            item.pop("approved_via", None)
            item.pop("approved_host_context_revision", None)
            for variant in item.get("variants") or []:
                if isinstance(variant, dict):
                    variant["status"] = "invalidated"
        if isinstance(value, (dict, list)):
            write_json(project_id, name, value)
    revision = int(project.get("host_context_revision") or 0)
    if "topics.json" not in affected:
        topics = read_json(project_id, "topics.json", [])
        for topic in topics:
            if isinstance(topic, dict) and topic.get("status") != "invalidated":
                topic["host_context_revision"] = revision
        write_json(project_id, "topics.json", topics)
    root = project_dir(project_id)
    for path in sorted((root / "outlines").glob("*.json")):
        name = str(path.relative_to(root))
        if name in affected:
            continue
        outline = read_json(project_id, name, {})
        if outline and outline.get("status") != "invalidated":
            outline["host_context_revision"] = revision
            write_json(project_id, name, outline)
    if "topics.json" in affected:
        project["selected_topic_id"] = ""
    project.pop("last_deck", None)
    project["status"] = "needs_revision"
    project.setdefault("invalidations", []).append({
        "at": iso(now_utc()), "changed": list(changed), "changed_paths": list(changed_paths),
        "affected": list(affected), "reason": "host_context_changed",
    })


def _sync_project(project: Dict[str, Any], context: Dict[str, Any]) -> None:
    for key in SCALAR_KEYS:
        if key == "notes":
            continue
        if key in context:
            project[key] = context[key]
        elif key == "seed_type":
            project[key] = "unknown"
        else:
            project[key] = ""
    seed = project.setdefault("seed", {})
    seed["notes"] = context.get("notes", "")
    seed["urls"] = list(context.get("urls") or [])
    project["constraints"] = copy.deepcopy(context.get("constraints") or {})
    project["product"] = copy.deepcopy(context.get("product") or {})
    primary = context.get("primary_platform") or ""
    if primary:
        project["platforms"] = sorted(set(project.get("platforms") or []) | {primary})
    project["host_context"] = copy.deepcopy(context)


def apply_to_project(project_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    from .projects import load_project, record_event, save_project
    normalized = normalize(payload)
    project = load_project(project_id)
    before = _current_context(project, str(normalized["schema"]))
    if normalized["schema"] == LEGACY_SCHEMA:
        effective = _legacy_context(project, payload, normalized)
    else:
        effective = copy.deepcopy(before)
        if "source" in normalized:
            effective.setdefault("source", {}).update(copy.deepcopy(normalized["source"]))
        for operation in normalized["operations"]:
            _apply_operation(effective, operation)
    effective["schema"] = normalized["schema"]
    all_changed = _changed_paths(before, effective)
    changed_paths = [path for path in all_changed if not path.startswith("/source")]
    changed = sorted({path.split("/")[1] for path in changed_paths})
    source_changed = any(path.startswith("/source") for path in all_changed)
    if not changed and not source_changed and project.get("host_context") == effective:
        return project

    _sync_project(project, effective)
    invalidated: List[str] = []
    if changed:
        project["host_context_revision"] = int(project.get("host_context_revision") or 0) + 1
        affected = _affected(project, changed, changed_paths)
        _invalidate(project, affected, changed, changed_paths)
        invalidated = affected
    else:
        project["host_context_revision"] = int(project.get("host_context_revision") or 0)
    save_project(project)
    record_event(project_id, "host_context_applied", {
        "source": effective.get("source") or {}, "changed": changed,
        "changed_paths": changed_paths, "invalidated": invalidated,
        "host_context_revision": project["host_context_revision"],
    })
    return project
