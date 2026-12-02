from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import creative as creative_mod
from . import knowledge, platforms, projects, review as review_mod, routing
from .normalize import clean_text, iso, now_utc
from .projects import load_project, project_dir, read_json, read_jsonl

DECK_SCHEMA = "folovo.deck/1"
BRIEF_SCHEMA = "my-voice.deck-brief/1"

# 三档生产路径：结构草稿 → 专业版 → 创意版。
# 档位决定页序、是否绑定设计令牌、以及能不能对外；它不是排版主题。
# `structural-draft` 沿用 deck-brief 既有取值，不为了改名去动下游合同。
DRAFT_TIER = "structural-draft"
DECK_TIERS = (DRAFT_TIER, "professional", "creative")

# 创意版的验收标准：没有这些就不许自称 creative。
CREATIVE_ACCEPTANCE = (
    "概念一句话：这套视觉要让人记住什么，且必须能被证据支持",
    "视觉参考 3–5 张（My Voice contract §3 的边界），并写明取用其中哪一部分",
    "先出 Hero / 证据 / 论证 / 收尾 四页原型，评审通过后再铺全篇",
    "设计令牌与图形母题写进 deck-brief 的 creative 块，换机器也能复现",
    "产品负责人签核后才算创意版；签核前状态是 pending_human_signoff",
)

TIER_NOTES = {
    DRAFT_TIER: (
        "结构草稿：证据、页序与缺口已就位，但未经过 My Voice 的 Creative Direction、"
        "视觉参考和 4 页原型评审。对外 BP/发布会/品牌材料请用 My Voice 重做视觉。"
    ),
    "professional": (
        "专业版：议程、逐节论证、证据附录与讲者备注已铺满，用 My Voice 现有组件直接渲染。"
        "未经 Creative Direction 与视觉参考评审，可内部或客户讨论用，不算品牌级创意稿。"
    ),
    "creative": (
        "创意版：已绑定 My Voice Creative Direction 与设计令牌；概念、视觉参考与四页原型"
        "仍需人工签核，签核前不对外称「已完成创意设计」。"
    ),
}


def normalize_tier(value: str) -> str:
    """把用户写的档位收敛到三档；认不出的一律按结构草稿处理。"""
    text = str(value or "").strip().lower()
    if text in ("creative", "creative-direction", "创意", "创意版"):
        return "creative"
    if text in ("professional", "pro", "专业", "专业版"):
        return "professional"
    return DRAFT_TIER


def design_system(home: str) -> Dict[str, Any]:
    """My Voice 的设计令牌身份：哪个版本、什么名字、在哪。"""
    if not home:
        return {}
    tokens_file = Path(home) / "design" / "tokens.json"
    try:
        data = json.loads(tokens_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        "name": str(data.get("name") or ""),
        "tokens_version": str(data.get("version") or ""),
        "path": str(tokens_file),
    }


def _discover_direction() -> Dict[str, Any]:
    record = knowledge.load_voice_module("creative_direction")
    home = str(record.get("home") or "")
    if not record.get("available"):
        reason = str(record.get("reason") or "找到 My Voice，但没有 creative_direction 模块")
        return {"available": False, "home": home,
                "reason": "My Voice Creative Direction 不可用：" + reason}
    return {"available": True, "home": home, "design_system": design_system(home),
            "module": knowledge.voice_identity(record),
            "instructions": str(record.get("text") or "")}


def creative_direction() -> Dict[str, Any]:
    """My Voice Creative Direction 是否真的可调用。

    能力发现不等于接入：模块缺失或共享层不可用时如实返回 unavailable，
    由调用方降到专业版并写明原因，不静默假装创意版。每次发现都记一条能力
    使用记录，否则「创意版从来没真正接上」这件事只在当次输出里存在。
    """
    body = _discover_direction()
    from . import capability_log

    capability_log.record(
        "creative_direction",
        status="ok" if body.get("available") else "fallback",
        fallback="" if body.get("available") else str(body.get("reason") or ""),
        detail=str(body.get("home") or ""),
        once_key="creative:%s:%s" % ("ok" if body.get("available") else "fallback",
                                     body.get("reason") or body.get("home") or ""),
    )
    return body


def document_renderer() -> Dict[str, Any]:
    record = knowledge.load_voice_module("document_renderer")
    if not record.get("available"):
        return record
    if not record.get("executables"):
        return dict(record, available=False, text="",
                    reason="My Voice document_renderer declares no executable")
    return record


def myvoice_home() -> Optional[Path]:
    """Return the home of the manifest-declared renderer, if it is executable."""
    record = document_renderer()
    return Path(str(record.get("home"))) if record.get("available") else None


def _approved_platform_variant(project_id: str, draft: Dict[str, Any],
                               platform: str) -> Optional[Dict[str, Any]]:
    """Return the addressed variant; the shared validator rejects stale approval."""
    for item in draft.get("variants") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("platform") or "") != platform:
            continue
        variant_id = str(item.get("draft_id") or item.get("id") or "")
        if not variant_id:
            continue
        variant = read_json(project_id, f"drafts/{variant_id}.json", {})
        if variant and str(variant.get("platform") or "") == platform:
            return variant
    return None


def renderer_identity(record: Dict[str, Any]) -> Dict[str, str]:
    identity = knowledge.voice_identity(record)
    executable = (identity.get("executables") or [{}])[0]
    return {
        "name": "document_renderer",
        "home": identity["home"],
        "manifest_version": identity["manifest_version"],
        "module_version": identity["module_version"],
        "version": identity["module_version"] or "unknown",
        "entry": identity["entry"],
        "manifest_sha256": identity["manifest_sha256"],
        "entry_sha256": identity["entry_sha256"],
        "executable": str(executable.get("path") or ""),
        "executable_sha256": str(executable.get("sha256") or ""),
        "fingerprint": str(executable.get("sha256") or ""),
        "compatibility": "unknown",
    }


def _platform_name(platform: str) -> str:
    profiles = platforms.load_profiles()
    profile = profiles.get(platform) or {}
    return str(profile.get("name") or platform or "未指定平台")


def _review_for(project_id: str, draft_id: str) -> Dict[str, Any]:
    # 变体有独立审查；先读该草稿自己的记录，再回退基准稿 R1。
    specific = read_json(project_id, f"reviews/{draft_id}.json", {}) if draft_id else {}
    if specific:
        return specific
    return read_json(project_id, "reviews/R1.json", {})


def _topic_for(project: Dict[str, Any], outline: Dict[str, Any]) -> Dict[str, Any]:
    topics = read_json(project["id"], "topics.json", [])
    selected = project.get("selected_topic_id") or outline.get("topic_id")
    for topic in topics:
        if topic.get("id") == selected:
            return topic
    return {}


def _preferred_ids(topic: Dict[str, Any], outline: Dict[str, Any]) -> set:
    preferred = set(topic.get("evidence_ids") or [])
    for section in outline.get("sections") or []:
        preferred.update(section.get("evidence_ids") or [])
    return preferred


def _rows_from_facts(project_id: str, preferred: set, limit: int = 4,
                     strict: bool = False) -> List[Dict[str, Any]]:
    """把事实账本折成演示用行；``strict`` 只要命中所选证据的事实。"""
    items = {
        str(item.get("evidence_id")): item
        for item in read_jsonl(project_id, "items.jsonl")
        if item.get("evidence_id")
    }
    facts = [fact for fact in read_jsonl(project_id, "facts.jsonl") if isinstance(fact, dict)]

    def score(fact: Dict[str, Any]) -> tuple:
        ids = set(fact.get("evidence_ids") or [])
        return (
            1 if ids & preferred else 0,
            1 if fact.get("status") == "supported" else 0,
            len(ids),
        )

    rows: List[Dict[str, Any]] = []
    seen = set()
    for fact in sorted(facts, key=score, reverse=True):
        statement = clean_text(fact.get("statement"), 140)
        if not statement or statement in seen:
            continue
        if strict and not (set(fact.get("evidence_ids") or []) & preferred):
            continue
        seen.add(statement)
        evidence_ids = [str(item) for item in fact.get("evidence_ids") or []]
        evidence_id = evidence_ids[0] if evidence_ids else str(fact.get("fact_id") or "F?")
        item = items.get(evidence_id) or {}
        source = fact.get("source_title") or ((item.get("source") or {}).get("name") or "")
        status = str(fact.get("status") or "unverified")
        if status not in ("supported", "partial", "unverified"):
            status = "unverified"
        rows.append(
            {
                "id": evidence_id,
                "claim": statement,
                "source": clean_text(source, 48) or "来源未标",
                "date": str(item.get("published_at") or fact.get("published_at") or "")[:10],
                "status": status,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _fact_rows(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any], limit: int = 4) -> List[Dict[str, Any]]:
    return _rows_from_facts(project_id, _preferred_ids(topic, outline), limit)


def _gap_text(project: Dict[str, Any], coverage: Dict[str, Any]) -> str:
    gaps = [str(item) for item in coverage.get("gaps") or [] if str(item).strip()]
    accepted = (project.get("accepted_gaps") or {}).get("gaps") or []
    if gaps:
        text = "；".join(gaps[:3])
        if accepted:
            text += "（已接受，原因见项目记录）"
        return text
    return "未记录覆盖缺口；这不等于没有缺口，发布前仍需人工复核。"


def _outline_steps(outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    sections = [item for item in outline.get("sections") or [] if isinstance(item, dict)][:5]
    steps = []
    for index, section in enumerate(sections, start=1):
        heading = clean_text(section.get("heading") or f"第 {index} 节", 40)
        purpose = clean_text(section.get("purpose") or "", 90)
        points = "；".join(str(item) for item in (section.get("key_points") or [])[:2])
        desc = purpose or "本节按大纲展开。"
        detail = clean_text(points, 70)
        evidence = [str(item) for item in section.get("evidence_ids") or []]
        steps.append(
            {
                "no": f"{index:02d}",
                "title": heading,
                "desc": desc,
                "detail": detail,
                "output": " · ".join(evidence) if evidence else "未标证据",
            }
        )
    return steps


def _variant_count(project_id: str, draft: Dict[str, Any]) -> int:
    variants = draft.get("variants") or []
    if variants:
        return len(variants)
    return len(list(project_dir(project_id).glob(f"drafts/{draft.get('id', 'D1')}-*.json")))


def build_brief(
    project_id: str,
    draft_id: str = "D1",
    theme: str = "executive-editorial",
    platform: str = "",
    tier: str = "",
) -> Dict[str, Any]:
    project = load_project(project_id)
    draft = read_json(project_id, f"drafts/{draft_id}.json", {})
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    projects.require_current_dependency(project, draft, "草稿")
    if draft.get("status") != "approved":
        raise ValueError("草稿尚未批准；先 review 再 approve")
    platform = (platform or draft.get("platform") or project.get("primary_platform") or "wechat").strip()
    variant = _approved_platform_variant(project_id, draft, platform)
    variant_state = "base"
    if variant is not None:
        draft = variant
        variant_state = str(variant.get("id") or platform)
    review = _review_for(project_id, str(draft.get("id") or draft_id))
    projects.require_current_approval(project, draft, review)
    markdown = str(draft.get("markdown") or "")

    outline_id = str(draft.get("outline_id") or "O1")
    outline = read_json(project_id, f"outlines/{outline_id}.json", {})
    if not outline:
        raise FileNotFoundError(f"outline not found: {outline_id}")
    topic = _topic_for(project, outline)
    coverage = read_json(project_id, "coverage.json", {}) or {}
    items = read_jsonl(project_id, "items.jsonl")
    facts = read_jsonl(project_id, "facts.jsonl")
    fact_rows = _fact_rows(project_id, topic, outline)
    if not fact_rows:
        raise ValueError("证据账本没有可用事实；先 research，不能用一个空事实页代替")

    # 档位：没指定就按生产意图的默认档（报告/BP → 专业版）；创意版要真的能调到
    # Creative Direction，调不到就降到专业版并写明原因。
    explicit_tier = str(tier or "").strip()
    plan_tier = str(routing.for_project(project).get("deck_tier") or DRAFT_TIER)
    requested_tier = normalize_tier(explicit_tier or plan_tier)
    tier_from_plan = not explicit_tier
    tier_state = requested_tier
    direction: Dict[str, Any] = {}
    creative_unavailable = ""
    if requested_tier == "creative":
        direction = creative_direction()
        if not direction.get("available"):
            tier_state = "professional"
            creative_unavailable = str(direction.get("reason") or "")

    platform_name = _platform_name(platform)
    title = clean_text(project.get("title") or topic.get("title") or "内容演示", 100)
    fact_statements = {clean_text(fact.get("statement"), 160) for fact in facts}
    claim = clean_text(topic.get("thesis") or "", 160)
    if claim in fact_statements:
        claim = ""
    thesis = claim or f"基于 {len(items)} 条证据 / {int(coverage.get('independent_sources') or 0)} 个独立来源的内容演示；结论与缺口见稿。"
    closing_statement = claim or title
    verdict = str(review.get("verdict") or "UNREVIEWED")
    verdict_short = verdict.replace("PASS_WITH_GAP", "PASS*")
    evidence_count = len(items)
    fact_count = len(facts)
    independent = int(coverage.get("independent_sources") or 0)
    word_count = int(draft.get("word_count") or len(re.sub(r"\s", "", markdown)))
    variants = _variant_count(project_id, draft)
    gaps = [str(item) for item in coverage.get("gaps") or [] if str(item).strip()]
    today = iso(now_utc())[:10]

    hero = {
        "component": "brand.hero-statement",
        "data": {
            "eyebrow": "FOLOVO / EVIDENCE TO DECK",
            "statement": title,
            "lede": thesis,
            "proof_points": [
                {"value": str(evidence_count), "label": "条证据"},
                {"value": str(independent), "label": "个独立来源"},
                {"value": str(word_count), "label": "字成稿"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today, verdict_short],
            "source": f"来源：Folovo 证据账本；{evidence_count} 条证据 / {independent} 个独立来源",
            "motif": "rings",
        },
        "notes": "开场只讲一句：这篇稿子基于哪些证据，结论是什么。不要补页面上没有的数字。",
    }
    evidence = {
        "component": "evidence.fact-grid",
        "data": {
            "eyebrow": "证据 / EVIDENCE",
            "title": "支撑判断的事实，与仍未覆盖的缺口",
            "lede": "每条事实保留证据编号、来源和原文；缺口不补记忆。",
            "facts": fact_rows,
            "gap": _gap_text(project, coverage),
            "variant": "lead",
            "source": "来源：Folovo 证据账本；事实与引语见导出附录",
        },
        "notes": "逐条讲事实，再讲缺口；不要把相关性说成因果。",
    }
    steps = _outline_steps(outline)
    def _step_weight(step: Dict[str, Any]) -> int:
        return len([item for item in str(step.get("output") or "").split(" · ") if item and item != "未标证据"])
    active_step = max(steps, key=_step_weight)["no"] if steps else ""
    structure = {
        "component": "workflow.animated-flow",
        "data": {
            "eyebrow": "论证结构 / ARGUMENT",
            "title": "文章的五步论证，每步都有证据",
            "lede": "按已确认大纲展开；没有证据的段落退回补料。",
            "steps": steps,
            "output_label": "本节证据",
            "variant": "focus",
            "active_step": active_step,
            "note_left": f"大纲 {outline_id} · {len(steps)} 节",
            "note_right": f"质量门：{verdict}",
            "source": "来源：Folovo 已确认大纲与证据账本",
        },
        "notes": "按节讲论证链；某节没有证据编号时，明确说这是待补项。",
    }
    deliverables = {
        "component": "product.business-bento",
        "data": {
            "eyebrow": "交付 / DELIVERABLES",
            "title": "一篇成稿，四种可交付形态",
            "lede": "同一套事实，按用途拆开；不改变数字和引语。",
            "variant": "hero",
            "items": [
                {
                    "label": "成稿",
                    "value": f"{word_count} 字",
                    "desc": "已批准的平台成稿；引用与证据附录随稿导出。",
                    "span": "wide",
                    "accent": True,
                },
                {
                    "label": "平台变体",
                    "value": f"{variants} 个",
                    "desc": "同一事实下的结构、长度和语气变体；每个变体独立复核。",
                    "span": "normal",
                    "accent": False,
                },
                {
                    "label": "证据附录",
                    "value": f"{evidence_count} 条",
                    "desc": f"{fact_count} 条事实；来源、引语和口径保留。",
                    "span": "normal",
                    "accent": False,
                },
                {
                    "label": "演示稿",
                    "value": "5 页",
                    "desc": "My Voice 组件渲染的静态 HTML；可打印 PDF，暂不导出 PPTX。",
                    "span": "wide",
                    "accent": False,
                },
            ],
            "source": "来源：Folovo 导出清单；平台变体数量来自项目草稿",
        },
        "notes": "说明每种交付物能做什么、不能做什么；PPTX 尚未实现，不要承诺。",
    }
    closing = {
        "component": "brand.hero-statement",
        "data": {
            "eyebrow": "结论 / TAKEAWAY",
            "statement": closing_statement,
            "lede": "证据、限制和平台变体都在导出包中；发布前由人确认缺口。",
            "proof_points": [
                {"value": verdict_short, "label": "质量门"},
                {"value": str(len(gaps)), "label": "个未覆盖缺口"},
                {"value": str(variants), "label": "个平台变体"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today],
            "source": "来源：Folovo 质量门与覆盖记录；本页不新增事实",
            "motif": "line",
        },
        "notes": "收束到结论和下一步；如果 verdict 是 PASS_WITH_GAP，明确说出缺口。",
    }
    slides: List[Dict[str, Any]] = [hero, evidence, structure, deliverables, closing]
    if tier_state != DRAFT_TIER:
        body = [hero, _agenda_page(outline, outline_id, verdict_short), evidence, structure]
        body.extend(_section_pages(project_id, outline))
        appendix = _appendix_page(project_id, topic, outline, shown=len(fact_rows))
        if appendix is not None:
            body.append(appendix)
        body.extend([deliverables, closing])
        slides = body
    deliverables["data"]["items"][3]["value"] = f"{len(slides)} 页"

    creative_block: Dict[str, Any] = {
        "requested": requested_tier,
        "requested_from_plan": tier_from_plan,
        "mode": tier_state,
        "design_tier": tier_state,
        "concept": "一条从证据到成稿的论证线",
        "motif": "evidence-line",
        "note": TIER_NOTES[tier_state],
    }
    if creative_unavailable:
        creative_block["creative_unavailable"] = creative_unavailable
    if tier_state == "creative":
        # 创意规划从这一版专业页序与证据账本推出来：能填的填来源，填不了的列进 pending。
        # 页序本身不改，创意档仍然把自由页面交给宿主设计。
        plan = creative_mod.build_plan(
            home=str(direction.get("home") or ""),
            module=direction.get("module") or {},
            business_goal=project.get("title") or title,
            audience=project.get("audience") or "",
            facts=facts,
            gaps=gaps,
            slides=slides,
            outline=outline,
            closing_statement=closing_statement,
        )
        creative_block["design_system"] = direction.get("design_system") or {}
        creative_block["acceptance"] = list(CREATIVE_ACCEPTANCE)
        creative_block["review"] = {"status": "pending_human_signoff",
                                    "criteria": list(CREATIVE_ACCEPTANCE)}
        creative_block["status"] = "awaiting_host_design"
        creative_block["module"] = direction.get("module") or {}
        creative_block["instructions"] = direction.get("instructions") or ""
        creative_block["plan"] = plan
        creative_block["pending"] = list(plan.get("pending") or [])
        slides = []
    material = {
        "goal": project.get("title") or title,
        "audience": project.get("audience") or "",
        "platform": platform,
        "draft": markdown,
        "outline": outline,
        "facts": facts,
        "evidence": items,
        "coverage": coverage,
    }
    return {
        "schema": BRIEF_SCHEMA,
        "id": f"folovo-{project_id}-{draft_id}",
        "title": title,
        "subtitle": claim or "证据、限制与下一步",
        "theme": theme,
        "brand": "FOLOVO / DECK",
        "audience": clean_text(project.get("audience") or "", 60),
        "date": today,
        "source_note": "Folovo 证据稿 · 发布前复核",
        "platform": platform,
        "creative": creative_block,
        "material": material,
        "source": {
            "project_id": project_id,
            "draft_id": draft_id,
            "outline_id": outline_id,
            "topic_id": topic.get("id") or "",
            "review_verdict": verdict,
            "draft_sha256": review.get("content_sha256") or review_mod.content_sha256(markdown),
            "platform_variant": variant_state,
            "evidence_count": evidence_count,
            "fact_count": fact_count,
            "independent_sources": independent,
            "gaps": gaps,
        },
        "slides": slides,
    }


def _section_pages(project_id: str, outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    """逐节论证页：每节一页，本节证据原样带出来，没证据就说没证据。"""
    pages: List[Dict[str, Any]] = []
    sections = [item for item in outline.get("sections") or [] if isinstance(item, dict)][:6]
    for index, section in enumerate(sections, start=1):
        heading = clean_text(section.get("heading") or f"第 {index} 节", 40)
        purpose = clean_text(section.get("purpose") or "", 90) or "本节按大纲展开。"
        evidence_ids = {str(item) for item in section.get("evidence_ids") or []}
        rows = _rows_from_facts(project_id, evidence_ids, limit=3, strict=True) if evidence_ids else []
        for point in (section.get("key_points") or [])[:max(0, 3 - len(rows))]:
            text = clean_text(point, 140)
            if text:
                rows.append({"id": "—", "claim": text, "source": "本节未标证据",
                             "date": "", "status": "unverified"})
        if not rows:
            rows = [{"id": "—", "claim": "本节还没有可用事实，属于待补项。",
                     "source": "本节未标证据", "date": "", "status": "unverified"}]
        pages.append(
            {
                "component": "evidence.fact-grid",
                "data": {
                    "eyebrow": f"论证 {index:02d} / ARGUMENT",
                    "title": heading,
                    "lede": purpose,
                    "facts": rows,
                    "variant": "lead",
                    "source": "来源：Folovo 证据账本与已确认大纲；未标证据的条目不得当作事实引用",
                },
                "notes": "先讲本节主张，再逐条给出证据编号；「本节未标证据」要在嘴上说明是待补项。",
            }
        )
    return pages


def _agenda_page(outline: Dict[str, Any], outline_id: str, verdict_short: str) -> Dict[str, Any]:
    milestones = []
    for index, section in enumerate(
            [item for item in outline.get("sections") or [] if isinstance(item, dict)][:6], start=1):
        evidence = [str(item) for item in section.get("evidence_ids") or []]
        milestones.append(
            {
                "phase": f"{index:02d}",
                "name": clean_text(section.get("heading") or f"第 {index} 节", 40),
                "desc": clean_text(section.get("purpose") or "本节按大纲展开。", 80),
                "evidence": ("本节证据：" + " · ".join(evidence)) if evidence else "本节未标证据",
                "now": index == 1,
            }
        )
    return {
        "component": "roadmap.milestone-story",
        "data": {
            "eyebrow": "议程 / AGENDA",
            "title": "接下来按这条论证线走",
            "lede": "每节都有对应的证据编号；没有证据的节，当场标出来。",
            "milestones": milestones,
            "source": f"来源：Folovo 已确认大纲 {outline_id}",
            "focus": f"质量门：{verdict_short}；缺口在证据页单列。",
        },
        "notes": "这页只报议程和节次，不新增事实；讲完直接进证据页。",
    }


def _appendix_page(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any],
                   shown: int) -> Optional[Dict[str, Any]]:
    rows = _rows_from_facts(project_id, _preferred_ids(topic, outline), limit=40)
    rest = rows[shown:]
    if not rest:
        return None
    return {
        "component": "evidence.fact-grid",
        "data": {
            "eyebrow": "附录 / APPENDIX",
            "title": "其余事实仍在账本里",
            "lede": "正文没引用的证据不丢；回答提问时从这里取。",
            "facts": rest[:12],
            "variant": "compact",
            "source": "来源：Folovo 证据账本附录；编号与日期保留",
        },
        "notes": "附录不逐条讲，只说明「还有这些」；被追问时再翻。",
    }


def _write_notes(brief: Dict[str, Any], path: Path) -> None:
    creative = brief.get("creative") or {}
    tier = str(creative.get("design_tier") or DRAFT_TIER)
    lines = [f"# {brief.get('title') or 'Folovo Deck'}", ""]
    lines.append(f"> {tier} · {creative.get('note') or TIER_NOTES[DRAFT_TIER]}")
    if creative.get("creative_unavailable"):
        lines.append(f"> 创意版未启用：{creative['creative_unavailable']}")
    if creative.get("review", {}).get("status"):
        lines.append(f"> 创意验收状态：{creative['review']['status']}（签核前不得对外称已完成创意设计）")
    lines.append("")
    if brief.get("subtitle"):
        lines.extend([brief["subtitle"], ""])
    source = brief.get("source") or {}
    lines.append(
        f"- 项目：{source.get('project_id')}｜草稿：{source.get('draft_id')}｜质量门：{source.get('review_verdict')}"
    )
    lines.append(f"- 证据：{source.get('evidence_count')} 条｜事实：{source.get('fact_count')} 条｜独立来源：{source.get('independent_sources')}")
    if source.get("gaps"):
        lines.append(f"- 未覆盖缺口：{'；'.join(source['gaps'])}")
    lines.append("")
    for index, slide in enumerate(brief.get("slides") or [], start=1):
        data = slide.get("data") or {}
        heading = data.get("title") or data.get("statement") or slide.get("component")
        lines.append(f"## {index:02d} · {heading}")
        lines.append("")
        lines.append(f"- 组件：`{slide.get('component')}`")
        if data.get("source"):
            source_text = str(data["source"])
            lines.append(f"- {source_text}" if source_text.startswith("来源：") else f"- 来源：{source_text}")
        if slide.get("notes"):
            lines.append(f"- 讲述：{slide['notes']}")
        lines.append("")
    lines.append("> 本文件由 Folovo 生成。演示稿是静态 HTML；PPTX 尚未实现。")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _note_render(renderer: str, ok: bool, error: str) -> None:
    """记一次渲染结果：my-voice 接上了记 ok，缺渲染器/超时/报错各记各的。"""
    from . import capability_log

    if renderer == "my-voice" and ok:
        status, fallback = "ok", ""
    elif renderer == "skipped":
        status, fallback = "ok", ""
    elif renderer == "missing":
        status, fallback = "fallback", "未找到 My Voice 渲染器，只生成了 deck-brief.json"
    else:
        status, fallback = "failed", error or f"渲染器返回 {renderer}"
    capability_log.record("deck_renderer", status=status, fallback=fallback,
                          detail=renderer)


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: List[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("style", "script"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("style", "script") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and str(data).strip():
            self.parts.append(str(data).strip())


def _creative_text(slides: List[Dict[str, Any]]) -> str:
    parser = _VisibleText()
    for slide in slides:
        parser.feed(str(slide.get("html") or ""))
    return "\n".join(parser.parts)


def apply_creative(project_id: str, draft_id: str, response: Dict[str, Any],
                   *, out: str = "") -> Dict[str, Any]:
    """Render a host-designed creative deck without prescribing its pages."""
    brief = build_brief(project_id, draft_id, tier="creative")
    if (brief.get("creative") or {}).get("status") != "awaiting_host_design":
        reason = (brief.get("creative") or {}).get("creative_unavailable") or "Creative Direction unavailable"
        raise ValueError(reason)
    plan = (brief.get("creative") or {}).get("plan") or {}
    checked = creative_mod.check_response(plan, response)
    concept = checked["concept"]
    references = checked["visual_references"]
    slides = response.get("slides") or []
    source_text = json.dumps(brief.get("material") or {}, ensure_ascii=False)
    allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", source_text))
    visible = _creative_text(slides)
    unsupported = sorted(set(re.findall(r"\d+(?:\.\d+)?%?", visible)) - allowed_numbers)
    if unsupported:
        raise ValueError("creative deck contains numbers absent from source material: %s" %
                         ", ".join(unsupported))
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    # 创意规划随稿件一起留档：谁按哪版模块、哪些字段是宿主写的、哪些仍然空着。
    plan_path = package / "creative-plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    plan_digest = "sha256:" + hashlib.sha256(
        json.dumps(plan, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    qa = dict(plan.get("visual_qa_contract") or {})
    mechanical = [dict(row) for row in qa.get("mechanical") or []]
    for row in mechanical:
        if row.get("check") == "numbers_traceable":
            row["status"] = "passed"  # 只代表数字都能回到材料里，不代表来源真实
    qa["mechanical"] = mechanical
    direction = {"concept": concept, "visual_references": references,
                 "module": plan.get("module") or {},
                 "slides": [{"title": str(slide.get("title") or ""),
                             "mode": str(slide.get("mode") or "Custom")} for slide in slides],
                 "contract": checked.get("filled") or {},
                 "open_fields": checked.get("open_fields") or [],
                 "visual_qa_contract": qa,
                 "plan": {"path": str(plan_path), "digest": plan_digest,
                          "module_version": (plan.get("module") or {}).get("version")},
                 "status": "pending_visual_qa"}
    (package / "creative-direction.json").write_text(
        json.dumps(direction, ensure_ascii=False, indent=2), encoding="utf-8")
    css = str(response.get("css") or "")
    sections = "\n".join(
        '<section class="slide" aria-label="%s">%s</section>' %
        (str(slide.get("title") or "Slide %d" % index).replace('"', "&quot;"), slide["html"])
        for index, slide in enumerate(slides, start=1))
    html = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title>
<style>html,body{margin:0;background:#111;color:#fff}body{font-family:system-ui,sans-serif}.slide{box-sizing:border-box;min-height:100vh;padding:5vw;overflow:hidden;position:relative}%s</style>
</head><body>%s</body></html>""" % (brief.get("title") or "Folovo Creative Deck", css, sections)
    html_path = package / "deck.html"
    html_path.write_text(html, encoding="utf-8")
    notes_path = package / "deck.md"
    notes_path.write_text("\n".join(["# %s" % (brief.get("title") or "Creative Deck"), "",
                                     concept, ""] + ["## %s" % (slide.get("title") or "Slide")
                                      for slide in slides]) + "\n", encoding="utf-8")
    manifest = {
        "schema": DECK_SCHEMA, "project_id": project_id, "draft_id": draft_id,
        "slide_count": len(slides), "components": [],
        "source": brief.get("source"), "creative": {
            "design_tier": "creative", "status": "pending_visual_qa",
            "concept": concept, "review": {"status": "pending_human_signoff"},
            "module": plan.get("module") or {},
            "plan": str(plan_path), "plan_digest": plan_digest,
            "module_version": (plan.get("module") or {}).get("version"),
            "open_fields": checked.get("open_fields") or [],
        },
        "brief": str(brief_path), "plan": str(plan_path),
        "notes": str(notes_path), "html": str(html_path),
        "renderer": "host", "generated_at": iso(now_utc()),
        "boundary": "宿主已生成实际 HTML；视觉质量、事实复核和负责人签核仍是独立验收",
    }
    manifest_path = package / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    project = load_project(project_id)
    project["last_deck"] = {"html": str(html_path), "brief": str(brief_path),
                            "manifest": str(manifest_path), "plan": str(plan_path),
                            "slide_count": len(slides),
                            "renderer": "host", "creative_status": "pending_visual_qa",
                            "generated_at": manifest["generated_at"]}
    projects.save_project(project)
    projects.record_event(project_id, "creative_deck_submitted",
                          {"draft_id": draft_id, "slides": len(slides),
                           "html": str(html_path), "status": "pending_visual_qa"})
    return {"ok": True, "project_id": project_id, "draft_id": draft_id,
            "package": str(package), "brief": str(brief_path), "notes": str(notes_path),
            "html": str(html_path), "manifest": str(manifest_path), "plan": str(plan_path),
            "renderer": "host", "slides": len(slides), "design_tier": "creative",
            "creative_status": "pending_visual_qa", "visual_qa": "required",
            "open_fields": checked.get("open_fields") or [],
            "boundary": manifest["boundary"]}


def _validate_render_output(html_path: Path, render_manifest: Path,
                            brief: Dict[str, Any]) -> tuple:
    if not html_path.is_file():
        return None, "渲染器返回成功但没有生成本次 deck.html"
    try:
        html_bytes = html_path.read_bytes()
    except OSError as exc:
        return None, "deck.html 不可读：%s" % exc
    if not html_bytes.strip():
        return None, "渲染器生成了空 deck.html"
    if not render_manifest.is_file():
        return None, "渲染器返回成功但没有生成本次 render-manifest.json"
    try:
        rendered_manifest = json.loads(render_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, "render-manifest.json 无效：%s" % exc
    if not isinstance(rendered_manifest, dict):
        return None, "render-manifest.json 必须是对象"
    expected = {
        "schema": "my-voice.deck-manifest/1",
        "title": brief.get("title") or "",
        "theme": brief.get("theme") or "executive-editorial",
        "slide_count": len(brief.get("slides") or []),
        "components": [slide.get("component") for slide in brief.get("slides") or []],
        "html": str(html_path.resolve()),
    }
    for key, value in expected.items():
        actual = rendered_manifest.get(key)
        if key == "html" and actual:
            actual = str(Path(str(actual)).expanduser().resolve())
        if actual != value:
            return None, "render-manifest.json 与本次 brief/output 不匹配：%s" % key
    return rendered_manifest, ""


def _executable_change_error(renderer: Dict[str, Any]) -> str:
    expected = (renderer.get("executables") or [{}])[0]
    try:
        path = Path(str(expected.get("path") or "")).resolve(strict=True)
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        return "renderer executable 执行后不可复读：%s" % exc
    if str(path) != str(expected.get("path") or "") or digest != expected.get("sha256"):
        return "renderer executable changed during rendering; output rejected"
    return ""


@contextmanager
def _render_publication_lock(package: Path):
    lock_path = package / ".render-publish.lock"
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _publish_render_output(staging: Path, html_path: Path, render_manifest: Path,
                           rendered_manifest: Dict[str, Any]) -> Dict[str, Any]:
    published = dict(rendered_manifest, html=str(html_path.resolve()))
    staged_manifest = staging / "render-manifest.json"
    staged_html = staging / "deck.html"
    staged_manifest.write_text(json.dumps(published, ensure_ascii=False, indent=2), encoding="utf-8")
    previous_html = staging / "previous.html"
    previous_manifest = staging / "previous-render-manifest.json"
    with _render_publication_lock(html_path.parent):
        html_quarantined = False
        manifest_quarantined = False
        html_published = False
        manifest_published = False
        try:
            if html_path.exists():
                html_path.replace(previous_html)
                html_quarantined = True
            if render_manifest.exists():
                render_manifest.replace(previous_manifest)
                manifest_quarantined = True
            staged_html.replace(html_path)
            html_published = True
            staged_manifest.replace(render_manifest)
            manifest_published = True
        except OSError:
            if html_published:
                html_path.unlink()
            if manifest_published:
                render_manifest.unlink()
            if html_quarantined:
                previous_html.replace(html_path)
            if manifest_quarantined:
                previous_manifest.replace(render_manifest)
            raise
    return published


def export_deck(
    project_id: str,
    draft_id: str = "D1",
    platform: str = "",
    out: str = "",
    theme: str = "",
    render: bool = True,
    tier: str = "",
    creative: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if creative is not None:
        return apply_creative(project_id, draft_id, creative, out=out)
    brief = build_brief(project_id, draft_id, theme=theme or "executive-editorial",
                        platform=platform, tier=tier)
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    notes_path = package / "deck.md"
    html_path = package / "deck.html"
    manifest_path = package / "manifest.json"
    render_manifest = package / "render-manifest.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_notes(brief, notes_path)

    result: Dict[str, Any] = {
        "ok": True,
        "project_id": project_id,
        "draft_id": draft_id,
        "package": str(package),
        "brief": str(brief_path),
        "notes": str(notes_path),
        "html": None,
        "renderer": "skipped",
        "slides": len(brief.get("slides") or []),
        "theme": brief.get("theme"),
        # 这次导出走的是哪一档：draft / professional / creative（含是否被降级）。
        "design_tier": (brief.get("creative") or {}).get("design_tier"),
        "tier_requested": (brief.get("creative") or {}).get("requested"),
        # 这次导出按哪一版平台口径生成：知识包升级后可复现当时的判断依据。
        "knowledge": platforms.knowledge_source(),
    }
    if render and (brief.get("creative") or {}).get("status") == "awaiting_host_design":
        # 创意规划先落盘：宿主拿到的是「哪些字段已按证据填好、哪些还得自己写」，
        # 不是一句「等设计」。
        plan = (brief.get("creative") or {}).get("plan") or {}
        plan_path = package / "creative-plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        result["plan"] = str(plan_path)
        result["open_fields"] = list(plan.get("pending") or [])
        result["ok"] = False
        result["renderer"] = "host_required"
        result["hint"] = (
            "创意版需要宿主按 creative-plan.json 的 pending 字段写概念、母题和视觉参考，"
            "再提交自由页面；不自动套固定模板"
        )
    elif render:
        renderer = document_renderer()
        if not renderer.get("available"):
            result["renderer"] = "missing"
            result["hint"] = (
                "未找到 manifest 声明且带 executable 的 My Voice document_renderer。"
                "安装 my-voice 或设置 FOLOVO_MYVOICE_HOME；deck-brief.json 已生成，可交给 My Voice 渲染。"
            )
            if renderer.get("reason"):
                result["error"] = str(renderer["reason"])
            result["ok"] = False
        else:
            result["renderer_identity"] = renderer_identity(renderer)
            executable = str(renderer["executables"][0]["path"])
            staging = Path(tempfile.mkdtemp(prefix=".render-", dir=str(package)))
            staged_brief = staging / "deck-brief.json"
            staged_html = staging / "deck.html"
            staged_manifest = staging / "render-manifest.json"
            staged_brief.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
            cmd = [
                sys.executable,
                executable,
                "--brief",
                str(staged_brief),
                "--out",
                str(staged_html),
                "--manifest-out",
                str(staged_manifest),
                "--json",
            ]
            if brief.get("theme"):
                cmd.extend(["--theme", str(brief["theme"])])
            try:
                try:
                    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
                except subprocess.TimeoutExpired:
                    completed = None
                    result["ok"] = False
                    result["renderer"] = "timeout"
                    result["error"] = (
                        "渲染器 180 秒内未返回；deck-brief.json 和讲者备注已保留，可重试或手动渲染")
                if completed is not None:
                    if completed.returncode != 0:
                        result["ok"] = False
                        result["renderer"] = "error"
                        result["error"] = (completed.stderr or completed.stdout or "renderer failed")[-1200:]
                    else:
                        try:
                            rendered = json.loads(completed.stdout.strip() or "{}")
                        except ValueError:
                            rendered = {}
                        error = _executable_change_error(renderer)
                        checked_manifest = None
                        if not error:
                            checked_manifest, error = _validate_render_output(
                                staged_html, staged_manifest, brief)
                        if not error:
                            try:
                                checked_manifest = _publish_render_output(
                                    staging, html_path, render_manifest, checked_manifest)
                            except OSError as exc:
                                error = "渲染输出发布失败：%s" % exc
                        if error:
                            result["ok"] = False
                            result["renderer"] = "error"
                            result["error"] = error
                        else:
                            result["renderer"] = "my-voice"
                            result["html"] = str(html_path)
                            result["render_manifest"] = str(render_manifest)
                            result["render"] = rendered
                            result["rendered_manifest"] = checked_manifest
            finally:
                shutil.rmtree(staging, ignore_errors=True)

    _note_render(result.get("renderer") or "skipped", result.get("ok") is True,
                 str(result.get("error") or ""))

    manifest = {
        "schema": DECK_SCHEMA,

        "project_id": project_id,
        "draft_id": draft_id,
        "platform": brief.get("platform"),
        "title": brief.get("title"),
        "theme": brief.get("theme"),
        "slide_count": len(brief.get("slides") or []),
        "components": [slide.get("component") for slide in brief.get("slides") or []],
        "source": brief.get("source"),
        "creative": brief.get("creative"),
        "brief": str(brief_path),
        "notes": str(notes_path),
        "html": result.get("html"),
        "render_manifest": result.get("render_manifest"),
        "renderer": result.get("renderer"),
        "renderer_identity": result.get("renderer_identity"),
        "generated_at": iso(now_utc()),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    result["manifest"] = str(manifest_path)

    project = load_project(project_id)
    project["last_deck"] = {
        "html": result.get("html"),
        "brief": str(brief_path),
        "manifest": str(manifest_path),
        "render_manifest": result.get("render_manifest"),
        "theme": brief.get("theme"),
        "slide_count": len(brief.get("slides") or []),
        "renderer": result.get("renderer"),
        "renderer_identity": result.get("renderer_identity"),
        "generated_at": manifest["generated_at"],
    }
    projects.save_project(project)
    projects.record_event(
        project_id,
        "deck_exported" if result["ok"] else "deck_export_failed",
        {
            "draft_id": draft_id,
            "html": result.get("html"),
            "renderer": result.get("renderer"),
            "slides": result.get("slides"),
        },
    )
    return result
