"""Three collaboration modes: who confirms the intermediate artifacts.

``copilot`` walks the user through topic and outline. ``delegated`` lets the
host confirm them from the stated goal and only stops at the final draft.
``managed`` also lets the host proceed, but keeps every hard gate (evidence,
platform, numbers, final approval) unchanged.

The mode changes *who confirms*, never *what must be true*. Evidence gates,
number checks, platform limits and final approval stay in force.
"""
from __future__ import annotations

from typing import Any, Dict

MODES = ("copilot", "delegated", "managed")


def normalize(mode: str) -> str:
    value = str(mode or "copilot").strip().lower()
    if value not in MODES:
        raise ValueError("unknown mode %r (expected %s)" % (mode, ", ".join(MODES)))
    return value


def gate_policy(mode: str, *, editorial_risk: str = "standard") -> Dict[str, Any]:
    mode = normalize(mode)
    elevated = editorial_risk in ("elevated", "high")
    if mode == "copilot" or elevated:
        topic = outline = True
    else:
        topic = outline = False
    return {
        "mode": mode,
        "editorial_risk": editorial_risk,
        "topic": topic,
        "outline": outline,
        "final_approval": True,
        "note": (
            "高影响内容：选题与大纲都由用户确认。" if elevated else
            "Copilot：选题与大纲都由用户确认。"
            if mode == "copilot" else
            "Delegated/Managed：宿主可按目标确认选题与大纲；证据门、平台限制、数字核查与成稿批准不变。"
        ),
    }


def apply(project_id: str, mode: str = "") -> Dict[str, Any]:
    """Read or set the persisted mode for one project."""
    from . import projects

    project = projects.load_project(project_id)
    if mode:
        project["mode"] = normalize(mode)
        projects.save_project(project)
    return gate_policy(project.get("mode") or "copilot",
                       editorial_risk=(project.get("constraints") or {}).get("editorial_risk", "standard"))
