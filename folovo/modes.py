"""Three collaboration modes: who confirms the intermediate artifacts.

``copilot`` walks the user through topic and outline. ``delegated`` lets the
host confirm them from the stated goal and only stops at the final draft.
``managed`` also lets the host proceed, but keeps every hard gate (evidence,
platform, numbers, final approval) unchanged.

The mode changes *who confirms*, never *what must be true*. Evidence gates,
number checks, platform limits and final approval stay in force.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

MODES = ("copilot", "delegated", "managed")
RISK_TIERS = ("low", "standard", "elevated", "high")


def normalize(mode: str) -> str:
    value = str(mode or "copilot").strip().lower()
    if value not in MODES:
        raise ValueError("unknown mode %r (expected %s)" % (mode, ", ".join(MODES)))
    return value


def _normalize_risk(risk_tier: Optional[str], editorial_risk: Optional[str]) -> str:
    raw = risk_tier if risk_tier is not None else (editorial_risk if editorial_risk is not None else "standard")
    value = str(raw or "standard").strip().lower()
    if value not in RISK_TIERS:
        raise ValueError("unknown risk_tier %r (expected %s)" % (raw, ", ".join(RISK_TIERS)))
    return value


def gate_policy(
    mode: str,
    risk_tier: Optional[str] = None,
    *,
    editorial_risk: Optional[str] = None,
) -> Dict[str, Any]:
    mode = normalize(mode)
    tier = _normalize_risk(risk_tier, editorial_risk)
    if tier == "low":
        return {
            "mode": mode,
            "editorial_risk": tier,
            "risk_tier": tier,
            "topic": False,
            "outline": False,
            "topic_confirmation": False,
            "outline_confirmation": False,
            "final_approval": False,
            "evidence_gate": False,
            "auto_deliver": True,
            "note": "低风险内容（润色/内部稿/个人整理）：跳过选题、大纲与人工签核门禁，保留非阻断审计日志。",
        }
    elevated = tier in ("elevated", "high")
    topic = outline = (mode == "copilot" or elevated)
    return {
        "mode": mode,
        "editorial_risk": tier,
        "risk_tier": tier,
        "topic": topic,
        "outline": outline,
        "topic_confirmation": topic,
        "outline_confirmation": outline,
        "final_approval": True,
        "evidence_gate": True,
        "auto_deliver": False,
        "note": (
            "高影响内容：选题、大纲与成稿均由具名用户确认，并保留完整证据门。" if elevated else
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
    constraints = project.get("constraints") or {}
    tier = constraints.get("risk_tier") or constraints.get("editorial_risk") or "standard"
    return gate_policy(project.get("mode") or "copilot", risk_tier=tier)
