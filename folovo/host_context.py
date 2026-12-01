"""Accept host-provided business context instead of re-asking the user.

A host agent already knows the product, audience and preferences from the
conversation. This module normalizes that context and applies only fields the
host explicitly provided. Credentials, private memory and whole conversation
history are not accepted; the host passes a small task-scoped context.
"""
from __future__ import annotations

from typing import Any, Dict

SCHEMA = "folovo.host-context/1"


def normalize(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("host context must be an object")
    if payload.get("schema") not in (None, SCHEMA):
        raise ValueError("host context schema must be %s" % SCHEMA)
    out: Dict[str, Any] = {"schema": SCHEMA}
    for key in ("title", "seed_type", "primary_platform", "audience", "language", "notes"):
        value = payload.get(key)
        if value is not None:
            out[key] = str(value).strip()
    urls = payload.get("urls") or []
    if not isinstance(urls, list):
        raise ValueError("host context urls must be an array")
    out["urls"] = [str(url).strip() for url in urls if str(url).strip()]
    constraints = payload.get("constraints") or {}
    if not isinstance(constraints, dict):
        raise ValueError("host context constraints must be an object")
    out["constraints"] = {str(key): value for key, value in constraints.items()}
    product = payload.get("product") or {}
    if not isinstance(product, dict):
        raise ValueError("host context product must be an object")
    out["product"] = {str(key): str(value).strip()
                      for key, value in product.items() if value is not None}
    source = payload.get("source") or {}
    if not isinstance(source, dict):
        raise ValueError("host context source must be an object")
    out["source"] = {str(key): str(value).strip()
                     for key, value in source.items() if value is not None}
    return out


def apply_to_project(project_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    from .projects import load_project, record_event, save_project
    context = normalize(payload)
    project = load_project(project_id)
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
    for key in ("length", "format", "angle_hint"):
        if key in context["constraints"]:
            constraints[key] = context["constraints"][key]
    project["host_context"] = context
    save_project(project)
    record_event(project_id, "host_context_applied",
                 {"source": context.get("source") or {}})
    return project
