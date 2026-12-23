"""Folovo product-side editorial DNA bridge.

Deeply embeds executive and business-communication standards into every stage
of Folovo (context -> topics -> outline -> draft -> review -> slide plan ->
design plan), backed by ``ovo_content.editorial_contract`` with a zero-dependency
standalone fallback.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from . import knowledge

FALLBACK_PROMPT_BLOCK = (
    "核心表达规范：用简单清晰、有人味的业务大白话写清楚「谁做什么、带来什么业务结果」；"
    "专业术语先说人话；标题直接写判断，不写主题词；"
    "删掉赋能、助力、打造、闭环、抓手、全链路、端到端、生态、护城河、无缝、一站式、强大、领先等空话，"
    "不用「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」；"
    "少说风险、拒绝免责腔，正文聚焦把事情做成，风险与限制只收束在结尾一处写清「已有解法 + 需决策方支持」；"
    "面向决策者坚持单一主口径、内容不跨节重复、严分实测真账与待验证目标；优先穿插真实产品素材与图表。"
)


def _shared():
    return knowledge._load("editorial_contract")


def _kind_for(project: Dict[str, Any], kind: str = "") -> str:
    if kind:
        return kind
    intent = str(project.get("intent") or "").lower()
    platform = str(project.get("primary_platform") or "").lower()
    if intent == "deck" or "deck" in platform or platform == "bp-deck":
        return "deck"
    return "report"


def resolve(project: Dict[str, Any], *, kind: str = "") -> Dict[str, Any]:
    effective_kind = _kind_for(project, kind)
    constraints = project.get("constraints") or {}
    audience = str(project.get("audience") or "")
    intent = str(project.get("intent") or "")
    mod = _shared()
    if mod is not None:
        return mod.resolve_profile(constraints, audience=audience, intent=intent, kind=effective_kind)
    return {
        "policy": "editorial-contract/1",
        "kind": effective_kind,
        "risk_posture": str(constraints.get("risk_posture") or "constructive"),
        "verbosity": str(constraints.get("verbosity") or ("executive_concise" if effective_kind == "deck" else "standard")),
        "disclosure_level": str(constraints.get("disclosure_level") or "internal"),
        "redline": list(constraints.get("redline") or []),
        "visual_assets": list(constraints.get("visual_assets") or []),
    }


def directives_for(project: Dict[str, Any], *, stage: str = "draft", kind: str = "") -> Dict[str, Any]:
    effective_kind = _kind_for(project, kind)
    constraints = project.get("constraints") or {}
    audience = str(project.get("audience") or "")
    intent = str(project.get("intent") or "")
    mod = _shared()
    if mod is not None:
        return mod.compile_directives(
            effective_kind, constraints=constraints, audience=audience, intent=intent, stage=stage
        )
    profile = resolve(project, kind=effective_kind)
    return {
        "profile": profile,
        "rules": {
            "risk_pages_max": 1,
            "risk_structure": "solved_by_team_plus_needs_support",
            "single_caliber_metrics": True,
            "one_home_per_topic": True,
            "plain_language_first": True,
            "target_slide_chars": [120, 420],
            "max_consecutive_text_only_slides": 2,
            "disclosure_level": profile["disclosure_level"],
            "redline_count": len(profile["redline"]),
        },
        "prompt_block": FALLBACK_PROMPT_BLOCK,
    }


def rules_for(project: Dict[str, Any], stage: str = "draft", kind: str = "") -> str:
    base = str(directives_for(project, stage=stage, kind=kind).get("prompt_block") or FALLBACK_PROMPT_BLOCK)
    try:
        from . import preference_learning
        learned = preference_learning.load_learned_voice_prompt()
    except Exception:  # noqa: BLE001
        learned = ""
    return f"{base}\n{learned}" if learned else base


def augment_prompt_pack(
    project: Dict[str, Any],
    stage: str,
    system: str,
    user_data: Dict[str, Any],
) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """Inject editorial rules, audience, disclosure level and visual assets into prompts."""
    compiled = directives_for(project, stage=stage)
    block = rules_for(project, stage)
    if stage != "seed_analyze" and block not in system:
        system = system.rstrip() + "\n\n" + block
    enriched = dict(user_data)
    enriched["audience"] = project.get("audience") or ""
    enriched["constraints"] = project.get("constraints") or {}
    enriched["editorial_profile"] = compiled["profile"]
    enriched["editorial_rules"] = compiled["rules"]
    vp = knowledge._load("visual_planner")
    if vp is not None and stage in ("draft", "platform_adapt"):
        source_md = str(user_data.get("canonical") or "")
        if not source_md and isinstance(user_data.get("outline"), dict):
            sec_lines = [
                f"## {s.get('heading', '')}\n{s.get('purpose', '')} {'；'.join(s.get('key_points') or [])}"
                for s in (user_data["outline"].get("sections") or []) if isinstance(s, dict)
            ]
            source_md = "\n\n".join(sec_lines)
        if source_md.strip():
            plat = str(project.get("primary_platform") or "")
            if isinstance(user_data.get("platform"), dict):
                plat = str(user_data["platform"].get("id") or plat)
            fmt = "wechat" if plat == "wechat" else ("deck" if compiled["profile"].get("kind") == "deck" else "html")
            enriched["visual_plan"] = vp.plan_visuals_for_document(
                source_md,
                target_format=fmt,
                title=str(project.get("title") or ""),
                visual_assets=compiled["profile"].get("visual_assets") or [],
            )
    return system, enriched, compiled


def outline_headings(project: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Constructive default outline sections (no forced defensive risk sprawl)."""
    profile = resolve(project)
    if profile.get("risk_posture") == "audit":
        return [
            ("核心结论与背景", "先说判断与业务背景"),
            ("关键事实与数据依据", "按因果排开可核验事实"),
            ("机制分析与核心约束", "讲清为什么会这样"),
            ("反方证据与风险边界", "列出反方线索与未验证缺口"),
            ("下一步验证与建议", "给出边界内可执行动作"),
        ]
    return [
        ("核心判断与要推动的结果", "开篇一句话说清目标、对象与核心结论"),
        ("关键事实与实测依据", "用一手数据或实证支撑判断，严分实测与待验证目标"),
        ("落地方案与推进节奏", "讲清怎么做、谁负责、关键交付物，一处讲透不重复"),
        ("业务结果与单一主口径", "用决策者一眼看懂的单一主口径写清投入与产出"),
        ("风险解法与需支持事项", "结尾一处集中交代「已有明确解法」与「需要决策方支持」的事项"),
    ]


def outline_instruction(project: Dict[str, Any]) -> str:
    profile = resolve(project)
    if profile.get("risk_posture") == "audit":
        return "可保留反方与风险边界一节；每节至少 1 个 evidence_id。"
    return (
        "聚焦怎么把事情做成，不为免责单开多个风险或止损章节；"
        "风险与限制只收束在最后一节（写清已有解法与需支持事项）；同一主题只在一节讲透；每节至少 1 个 evidence_id。"
    )


def closing_boundary_slide(
    project: Dict[str, Any],
    fact_rows: List[Dict[str, Any]],
    gaps: List[str],
    gap_text: str,
) -> Dict[str, Any]:
    """Constructive single closing slide for boundaries/risks + support."""
    profile = resolve(project, kind="deck")
    if profile.get("risk_posture") == "audit":
        title = ("2 条事实支持判断，" + str(len(gaps)) + " 个缺口未验证") if gaps else "事实已列出，未记录新的覆盖缺口"
        eyebrow = "证据边界"
    else:
        title = "风险解法与待支持事项：前提边界一次说清" if gaps else "关键依据已对齐，下一步直接推进验证"
        eyebrow = "证据边界与推进支持"
    return {
        "component": "evidence.fact-grid",
        "data": {
            "eyebrow": eyebrow,
            "title": title,
            "lede": "正文聚焦推进方案；所有前提边界与待确认项集中在本页一次性说明。",
            "facts": fact_rows[:2],
            "gap": gap_text,
            "variant": "compact",
            "source": "来源：Folovo 材料账本；完整事实与引语见导出附录",
        },
        "notes": "收尾一页集中讲清团队已有解法的挑战与需决策方支持的事项，不要在正文每页重复免责。",
    }


def audit_draft(
    project: Dict[str, Any],
    markdown: str,
    *,
    skeleton: bool = False,
) -> Dict[str, Any]:
    """Run shared editorial hygiene audit on a draft and map findings to review issues."""
    mod = _shared()
    if mod is None:
        return {"available": False, "verdict": "UNCHECKED", "findings": [], "issues": [], "fail": False, "warn": False}
    try:
        result = mod.audit_markdown_hygiene(
            markdown,
            constraints=project.get("constraints") or {},
            audience=str(project.get("audience") or ""),
            intent=str(project.get("intent") or ""),
            kind=_kind_for(project),
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "available": True,
            "verdict": "INDETERMINATE",
            "error": f"{type(exc).__name__}: {exc}",
            "findings": [],
            "issues": [],
            "fail": False,
            "warn": False,
        }
    issues: List[Dict[str, str]] = []
    has_fail = False
    has_warn = False
    for item in result.get("findings") or []:
        sev = str(item.get("severity") or "warning")
        code = str(item.get("code") or "editorial")
        detail = str(item.get("detail") or "")
        if sev == "info":
            continue
        if sev == "error" and not skeleton:
            has_fail = True
            issues.append({"level": "fail", "message": f"表达与规范[{code}]：{detail}"})
        else:
            has_warn = True
            issues.append({"level": "warn", "message": f"表达与规范[{code}]：{detail}"})
    return {
        "available": True,
        "policy": result.get("policy"),
        "profile": result.get("profile"),
        "verdict": result.get("verdict"),
        "counts": result.get("counts"),
        "findings": result.get("findings") or [],
        "visual_plan": result.get("visual_plan") or {},
        "issues": issues,
        "fail": has_fail,
        "warn": has_warn,
    }
