"""Accept a bounded host-provided business context and invalidate stale outputs."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .normalize import iso, now_utc

SCHEMA = "folovo.host-context/1"
TOP_LEVEL = {"schema", "title", "seed_type", "primary_platform", "audience", "language",
             "notes", "urls", "constraints", "product", "source"}
CONSTRAINT_KEYS = {"length", "format", "angle_hint", "tone", "forbidden", "marketing", "cta"}
PRODUCT_KEYS = {"name", "description", "url", "category", "stage", "audience"}
SOURCE_KEYS = {"host", "model", "session", "task_id"}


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
        if isinstance(item, (dict, list)) and key != "forbidden":
            raise ValueError("unsupported nested host context field: %s.%s" % (label, key))
        out[str(key)] = item
    return out


def normalize(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("host context must be an object")
    if payload.get("schema") not in (None, SCHEMA):
        raise ValueError("host context schema must be %s" % SCHEMA)
    unknown = sorted(set(payload) - TOP_LEVEL)
    if unknown:
        raise ValueError("unsupported host context fields: %s" % ", ".join(unknown))
    out: Dict[str, Any] = {"schema": SCHEMA}
    for key in ("title", "seed_type", "primary_platform", "audience", "language", "notes"):
        value = payload.get(key)
        if value is not None:
            out[key] = str(value).strip()
    urls = payload.get("urls") or []
    if not isinstance(urls, list):
        raise ValueError("host context urls must be an array")
    out["urls"] = [str(url).strip() for url in urls if str(url).strip()]
    out["constraints"] = _bounded_object(payload.get("constraints"), CONSTRAINT_KEYS, "constraints")
    product = _bounded_object(payload.get("product"), PRODUCT_KEYS, "product")
    source = _bounded_object(payload.get("source"), SOURCE_KEYS, "source")
    out["product"] = {key: str(value).strip() for key, value in product.items()
                      if value is not None}
    out["source"] = {key: str(value).strip() for key, value in source.items()
                     if value is not None}
    return out


def _affected(project: Dict[str, Any], changed: List[str]) -> List[str]:
    from .projects import project_dir
    root = project_dir(project["id"])
    draft_files = [str(path.relative_to(root)) for path in sorted((root / "drafts").glob("*.json"))]
    review_files = [str(path.relative_to(root)) for path in sorted((root / "reviews").glob("*.json"))]
    affected = []
    if any(key in changed for key in ("audience", "language", "title", "seed_type", "notes", "urls")):
        affected.extend(["topics.json"])
        affected.extend(str(path.relative_to(root)) for path in sorted((root / "outlines").glob("*.json")))
    affected.extend(draft_files)
    affected.extend(review_files)
    return [name for name in affected if (root / name).is_file()]


def _invalidate(project: Dict[str, Any], affected: List[str], changed: List[str]) -> None:
    if not affected:
        return
    from .projects import read_json, write_json
    project_id = project["id"]
    for name in affected:
        value = read_json(project_id, name, None)
        if isinstance(value, dict):
            value["status"] = "invalidated"
            value["invalidated_reason"] = "host_context_changed"
            value["invalidated_by"] = list(changed)
            write_json(project_id, name, value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    item["status"] = "invalidated"
                    item["invalidated_reason"] = "host_context_changed"
            write_json(project_id, name, value)
    if "topics.json" in affected:
        project["selected_topic_id"] = ""
    project["status"] = "needs_revision"
    project.setdefault("invalidations", []).append({
        "at": iso(now_utc()), "changed": list(changed), "affected": list(affected),
        "reason": "host_context_changed",
    })


def apply_to_project(project_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    from .projects import load_project, record_event, save_project
    context = normalize(payload)
    project = load_project(project_id)
    before = {
        key: project.get(key)
        for key in ("title", "seed_type", "primary_platform", "audience", "language")
    }
    before["notes"] = (project.get("seed") or {}).get("notes")
    before["urls"] = sorted((project.get("seed") or {}).get("urls") or [])
    before["constraints"] = dict(project.get("constraints") or {})
    changed = [key for key, value in before.items()
               if key not in ("constraints", "urls") and context.get(key) and context[key] != value]
    if context["urls"] and set(context["urls"]) != set(before["urls"] or []):
        changed.append("urls")
    if any(key in context["constraints"] and
           context["constraints"][key] != before["constraints"].get(key)
           for key in context["constraints"]):
        changed.append("constraints")
    changed = sorted(set(changed))

    if context.get("title"):
        project["title"] = context["title"]
    if context.get("seed_type"):
        project["seed_type"] = context["seed_type"]
    if context.get("primary_platform"):
        project["primary_platform"] = context["primary_platform"]
        project["platforms"] = sorted(set(project.get("platforms") or [])
                                      | {context["primary_platform"]})
    if context.get("audience"):
        project["audience"] = context["audience"]
    if context.get("language"):
        project["language"] = context["language"]
    seed = project.setdefault("seed", {})
    if context.get("notes"):
        seed["notes"] = context["notes"]
    if context.get("urls"):
        seed["urls"] = sorted(set(seed.get("urls") or []) | set(context["urls"]))
    constraints = project.setdefault("constraints", {})
    for key, value in context["constraints"].items():
        constraints[key] = value
    project["host_context"] = context
    project["host_context_revision"] = int(project.get("host_context_revision") or 0) + 1
    if changed:
        _invalidate(project, _affected(project, changed), changed)
    save_project(project)
    record_event(project_id, "host_context_applied", {
        "source": context.get("source") or {}, "changed": changed,
        "invalidated": (project.get("invalidations") or [{}])[-1].get("affected", [])
        if project.get("invalidations") else [],
    })
    return project
