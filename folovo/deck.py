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
from . import design as design_mod
from . import factcheck
from . import knowledge, platforms, projects, review as review_mod, routing
from .normalize import clean_text, iso, now_utc
from .projects import load_project, project_dir, read_json, read_jsonl

DECK_SCHEMA = "folovo.deck/1"
BRIEF_SCHEMA = "my-voice.deck-brief/1"
#: 共享层的确定性审查合同；本文件只负责组文档与执行，规则正本在 ovo_content.deck。
REVIEW_SCHEMA = "ovo.deck-review/1"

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
        "结构草稿：材料、页序与缺口已就位，但未经过 My Voice 的 Creative Direction、"
        "视觉参考和 4 页原型评审。对外 BP/发布会/品牌材料请用 My Voice 重做视觉。"
    ),
    "professional": (
        "专业版：阅读顺序、逐节展开、材料附录与讲者备注已铺满，用 My Voice 现有组件直接渲染。"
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


def renderer_identity(record: Dict[str, Any],
                      executable: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    identity = knowledge.voice_identity(record)
    executable = executable or (identity.get("executables") or [{}])[0]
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
        for key, limit in (("metric", 40), ("value", 24), ("unit", 12),
                           ("scope", 80), ("entity", 60)):
            value = fact.get(key)
            if value in (None, ""):
                continue
            rows[-1][key] = value if not isinstance(value, str) else clean_text(value, limit)
        if len(rows) >= limit:
            break
    return rows


def _fact_rows(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any], limit: int = 4) -> List[Dict[str, Any]]:
    return _rows_from_facts(project_id, _preferred_ids(topic, outline), limit)


def _metrics_from_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Facts that carry a value also carry what the number measures.

    A deck page may only show a prominent number when the ledger can say what
    it counts, over which population/period, and where it came from; otherwise
    the reader is left asking "5,000万次 of what?".
    """
    metrics: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("value") in (None, ""):
            continue
        metrics.append({
            "value": str(row.get("value")),
            "unit": str(row.get("unit") or ""),
            "label": clean_text(row.get("metric") or row.get("claim") or "", 40),
            "scope": clean_text(row.get("scope") or row.get("entity") or "", 80),
            "source": clean_text(row.get("source") or "", 120),
        })
    return metrics


def _gap_text(project: Dict[str, Any], coverage: Dict[str, Any]) -> str:
    gaps = [str(item) for item in coverage.get("gaps") or [] if str(item).strip()]
    accepted = (project.get("accepted_gaps") or {}).get("gaps") or []
    if gaps:
        text = "；".join(gaps[:3])
        if accepted:
            text += "（已接受，原因见项目记录）"
        return text
    return "未记录覆盖缺口；完整清单见证据附录。"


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
                "output": " · ".join(evidence) if evidence else "待补",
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
    thesis = claim or f"基于 {len(items)} 条证据 / {int(coverage.get('independent_sources') or 0)} 个独立来源的论证；结论与下一步见正文。"
    closing_statement = claim or title
    verdict = str(review.get("verdict") or "UNREVIEWED")
    verdict_short = {
        "PASS": "复核通过",
        "PASS_WITH_GAP": "复核通过，有未覆盖缺口",
        "FAIL": "复核未通过",
        "UNREVIEWED": "未复核",
    }.get(verdict, verdict)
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
            "eyebrow": "FOLOVO / 内容演示",
            "statement": title,
            "lede": thesis,
            "proof_points": [
                {"value": str(evidence_count), "label": "条证据"},
                {"value": str(independent), "label": "个独立来源"},
                {"value": str(word_count), "label": "字成稿"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today, verdict_short],
            "source": f"来源：Folovo 材料账本；{evidence_count} 条材料 / {independent} 个独立来源",
            "motif": "rings",
        },
        "notes": "开场只讲一句：这篇稿子基于哪些证据，结论是什么。不要补页面上没有的数字。",
    }
    boundary = {
        "component": "evidence.fact-grid",
        "data": {
            "eyebrow": "证据边界",
            "title": ("2 条事实支持判断，" + str(len(gaps)) + " 个缺口未验证") if gaps else "事实已列出，未记录新的覆盖缺口",
            "lede": "只列影响结论的材料与缺口；完整清单见导出附录。",
            "facts": fact_rows[:2],
            "gap": _gap_text(project, coverage),
            "variant": "compact",
            "source": "来源：Folovo 材料账本；完整事实与引语见导出附录",
        },
        "notes": "最后再讲这一页：一句事实、一句缺口、一句下一步；不要在正文每页重复。",
    }
    steps = _outline_steps(outline)
    def _step_weight(step: Dict[str, Any]) -> int:
        return len([item for item in str(step.get("output") or "").split(" · ") if item and item != "待补"])
    active_step = max(steps, key=_step_weight)["no"] if steps else ""
    structure = {
        "component": "workflow.animated-flow",
        "data": {
            "eyebrow": "文章怎么展开",
            "title": "文章按五步展开，每步都有依据",
            "lede": "按已确认大纲展开；没有材料的段落退回补料。",
            "steps": steps,
            "output_label": "本节证据",
            "variant": "focus",
            "active_step": active_step,
            "note_left": f"大纲 {outline_id} · {len(steps)} 节",
            "note_right": f"复核：{verdict_short}",
            "source": "来源：Folovo 已确认大纲与材料账本",
        },
        "notes": "按节讲文章怎么展开；某节没有来源编号时，明确说这是待补项。",
    }
    deliverables = {
        "component": "product.business-bento",
        "data": {
            "eyebrow": "交付内容",
            "title": "一份成稿，四种交付方式",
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
            "eyebrow": "结论",
            "statement": closing_statement,
            "lede": "把结论落到一个可执行的下一步。",
            "proof_points": [
                {"value": str(word_count), "label": "字成稿"},
                {"value": str(variants), "label": "个平台变体"},
                {"value": str(len(outline.get("sections") or [])), "label": "个章节"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today],
            "source": "来源：Folovo 已批准稿与大纲；本页不新增事实",
            "motif": "line",
        },
        "notes": "收束到结论和下一步；证据边界放到最后一页，不在正文重复。",
    }
    slides: List[Dict[str, Any]] = [hero, structure, deliverables, closing, boundary]
    if tier_state != DRAFT_TIER:
        body = [hero, _agenda_page(outline, outline_id, verdict_short), structure]
        body.extend(_section_pages(project_id, outline))
        body.extend([deliverables, closing])
        appendix = _appendix_page(project_id, topic, outline, shown=len(fact_rows))
        if appendix is not None:
            body.append(appendix)
        body.append(boundary)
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
                rows.append({"id": "—", "claim": text, "source": "待补",
                             "date": "", "status": "unverified"})
        if not rows:
            rows = [{"id": "—", "claim": "本节内容待补。",
                     "source": "待补", "date": "", "status": "unverified"}]
        pages.append(
            {
                "component": "evidence.fact-grid",
                "data": {
                    "eyebrow": f"第 {index} 节",
                    "title": heading,
                    "lede": purpose,
                    "facts": rows,
                    "variant": "lead",
                    "source": "来源：Folovo 材料账本与已确认大纲",
                },
                "notes": "先讲本节主张，再给出证据编号；待补项留到最后一页统一说明。",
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
                "evidence": ("本节证据：" + " · ".join(evidence)) if evidence else "待补",
                "now": index == 1,
            }
        )
    return {
        "component": "roadmap.milestone-story",
        "data": {
            "eyebrow": "阅读顺序",
            "title": "接下来按这条线展开",
            "lede": "按确认的大纲展开，不新增事实。",
            "milestones": milestones,
            "source": f"来源：Folovo 已确认大纲 {outline_id}",
            "focus": f"复核：{verdict_short}；证据边界在最后一页。",
        },
        "notes": "这页只报议程和节次，不新增事实；讲完直接进正文论证。",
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
            "eyebrow": "附录",
            "title": "其余材料与来源",
            "lede": "正文没引用的证据不丢；回答提问时从这里取。",
            "facts": rest[:12],
            "variant": "compact",
            "source": "来源：Folovo 材料账本附录；编号与日期保留",
        },
        "notes": "附录不逐条讲，只说明「还有这些」；被追问时再翻。",
    }


#: 逐槽文字预算：先算再排，避免把 90 字的段落塞进 40 字的槽位。
#: 单位是去除空白后的字符数；超了先删内容，不要靠缩字号。
SLOT_BUDGET = {"title": 24, "lede": 60, "claim": 40, "desc": 40, "notes": 160}


def _slot_texts(slide: Dict[str, Any]) -> List[tuple]:
    data = slide.get("data") or {}
    rows: List[tuple] = []
    for key in ("title", "statement"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            rows.append(("title", value))
    for key in ("lede", "subtitle"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            rows.append(("lede", value))
    for key in ("facts", "items", "steps", "milestones", "proof_points"):
        for row in data.get(key) or []:
            if not isinstance(row, dict):
                continue
            for field in ("claim", "desc", "label", "name", "text"):
                value = row.get(field)
                if isinstance(value, str) and value.strip():
                    rows.append(("desc" if field != "claim" else "claim", value))
    notes = slide.get("notes")
    if isinstance(notes, str) and notes.strip():
        rows.append(("notes", notes))
    return rows


def audit_brief(brief: Dict[str, Any]) -> Dict[str, Any]:
    """Check a deck brief for density and layout variety before rendering.

    This is advisory, not a gate: it catches the two failures that make a
    static deck feel either empty or unreadable. The renderer still owns the
    final visual decision.
    """
    slides = [slide for slide in brief.get("slides") or [] if isinstance(slide, dict)]
    issues: List[Dict[str, Any]] = []
    previous = ""
    run = 0
    for index, slide in enumerate(slides, start=1):
        component = str(slide.get("component") or "")
        data = slide.get("data") or {}
        title = clean_text(data.get("title") or data.get("statement") or component, 48)
        counts = {
            "evidence.fact-grid": len([item for item in data.get("facts") or [] if isinstance(item, dict)]),
            "workflow.animated-flow": len([item for item in data.get("steps") or [] if isinstance(item, dict)]),
            "product.business-bento": len([item for item in data.get("items") or [] if isinstance(item, dict)]),
            "roadmap.milestone-story": len([item for item in data.get("milestones") or [] if isinstance(item, dict)]),
            "brand.hero-statement": len([item for item in data.get("proof_points") or [] if isinstance(item, dict)]),
        }
        count = counts.get(component)
        limits = {
            "evidence.fact-grid": (2, 6),
            "workflow.animated-flow": (3, 6),
            "product.business-bento": (2, 4),
            "roadmap.milestone-story": (3, 6),
            "brand.hero-statement": (0, 3),
        }
        if count is not None and component in limits:
            low, high = limits[component]
            if count < low:
                issues.append({"slide": index, "kind": "sparse", "component": component,
                               "title": title, "count": count,
                               "detail": f"{component} 只有 {count} 个内容单元，页面可能过空"})
            elif count > high:
                issues.append({"slide": index, "kind": "dense", "component": component,
                               "title": title, "count": count,
                               "detail": f"{component} 有 {count} 个内容单元，超过建议上限 {high}"})
        if not str(slide.get("notes") or "").strip():
            issues.append({"slide": index, "kind": "missing-notes", "component": component,
                           "title": title, "detail": "缺少演讲备注，现场容易照读页面"})
        for slot, text in _slot_texts(slide):
            length = len(re.sub(r"\s", "", text))
            budget = SLOT_BUDGET.get(slot, 60)
            if length > budget:
                issues.append({"slide": index, "kind": "slot_over_budget",
                               "component": component, "title": title, "slot": slot,
                               "chars": length, "budget": budget,
                               "detail": "%s 槽位 %d 字，超过 %d 字预算；先删内容或拆页，不要缩字号"
                                         % (slot, length, budget)})
        if component and component == previous:
            run += 1
        else:
            previous = component
            run = 1
        if run == 3:
            issues.append({"slide": index, "kind": "repetition", "component": component,
                           "title": title, "count": run,
                           "detail": f"连续 3 页使用同一组件 {component}，建议插入图表、对比或分隔页"})
    return {
        "issues": issues,
        "count": len(issues),
        "ok": not issues,
    }


def _brief_slide_title(slide: Dict[str, Any]) -> str:
    data = slide.get("data") or {}
    return clean_text(data.get("title") or data.get("statement") or "", 120)


def _brief_visible_text(slide: Dict[str, Any]) -> str:
    """What a reader must read: title, lede/claim, gap and item labels."""
    data = slide.get("data") or {}
    parts: List[str] = [_brief_slide_title(slide)]
    for key in ("lede", "claim", "statement", "gap"):
        value = data.get(key)
        if isinstance(value, str):
            parts.append(value)
    for key in ("facts", "items", "steps", "milestones", "proof_points"):
        for row in data.get(key) or []:
            if not isinstance(row, dict):
                continue
            for field in ("claim", "label", "name", "desc", "text", "title"):
                value = row.get(field)
                if isinstance(value, str):
                    parts.append(value)
    return "\n".join(parts)


def _brief_text_chars(slide: Dict[str, Any]) -> int:
    return len(re.sub(r"\s", "", _brief_visible_text(slide)))


def _brief_role(index: int, total: int, component: str, eyebrow: str) -> str:
    composition = f"{component} {eyebrow}".lower()
    if index == 1:
        return "cover"
    if "agenda" in composition or "议程" in eyebrow:
        return "agenda"
    if "appendix" in composition or "附录" in eyebrow:
        return "appendix"
    if index == total:
        return "decision"
    if "fact-grid" in composition or composition.startswith("evidence"):
        return "evidence"
    if "chart" in composition or "metric" in composition:
        return "chart"
    return "argument"


def _brief_spine(brief: Dict[str, Any], pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rebuild the argument spine from the confirmed outline, without inventing it.

    Sections come from the outline; page ranges come from the ``论证 NN``
    eyebrow the professional tier already writes. Cover, agenda and closing
    pages become the opening/closing scenes instead of being left outside.
    """
    outline = (brief.get("material") or {}).get("outline") or {}
    sections = [row for row in outline.get("sections") or [] if isinstance(row, dict)][:6]
    if not sections:
        return []
    numbered: Dict[int, List[int]] = {}
    for page in pages:
        eyebrow = str(page.get("section") or "")
        for number in range(1, len(sections) + 1):
            if eyebrow.startswith("第 %d 节" % number) or eyebrow.startswith("论证 %02d" % number):
                numbered.setdefault(number, []).append(int(page["index"]))
    if not numbered:
        # 结构草稿没有逐节论证页；不拿封面/议程硬凑一条「主线」。
        return []
    first = min(min(rows) for rows in numbered.values())
    last = max(max(rows) for rows in numbered.values())
    fallback = clean_text(brief.get("subtitle") or brief.get("title") or "", 200)
    spine: List[Dict[str, Any]] = []
    opening = [page["index"] for page in pages if page["index"] < first]
    if opening and first <= len(pages):
        spine.append({"section": "开场", "takeaway": fallback, "pages": opening})
    for number, section in enumerate(sections, start=1):
        rows = numbered.get(number) or []
        if not rows:
            continue
        spine.append({
            "section": clean_text(section.get("heading") or "第 %d 节" % number, 60),
            "takeaway": clean_text(section.get("purpose") or section.get("heading") or fallback, 200),
            "pages": rows,
        })
    closing = [page["index"] for page in pages if page["index"] > last]
    if closing and last:
        spine.append({"section": "收尾", "takeaway": fallback, "pages": closing})
    return spine


def build_review_document(brief: Dict[str, Any], response: Optional[Dict[str, Any]] = None,
                          slides: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Turn a deck brief or a host creative submission into ``ovo.deck-review/1``.

    The host may declare ``canvas``, ``type_scale``, ``anchors`` and ``spine``
    under ``response["deck"]``; pages carry the same declarations per slide.
    Nothing is invented here: a missing declaration stays missing and the
    reviewer reports it instead of filling a default that looks verified.
    """
    contract = (response or {}).get("deck") or {}
    pages: List[Dict[str, Any]] = []
    if slides is not None:
        for index, slide in enumerate(slides, start=1):
            parser = _VisibleText()
            parser.feed(str(slide.get("html") or ""))
            visible = re.sub(r"\s", "", "".join(parser.parts))
            page = {
                "index": index,
                "title": clean_text(slide.get("title") or "", 120),
                "component": str(slide.get("mode") or "Custom"),
                "role": str(slide.get("role") or (
                    "cover" if index == 1 else
                    "decision" if index == len(slides) else "argument")),
                "text_chars": len(visible),
                "text": visible[:400],
            }
            for key in ("section", "theme", "claim", "notes", "min_font_px",
                        "title_font_px", "items", "claim_items", "covers", "geometry",
                        "visual", "label", "metrics", "blocks"):
                if slide.get(key) not in (None, "", [], {}):
                    page[key] = slide[key]
            if slide.get("boundary") is True:
                page["boundary"] = True
                page["role"] = "appendix"
            pages.append(page)
    else:
        brief_slides = [slide for slide in brief.get("slides") or [] if isinstance(slide, dict)]
        for index, slide in enumerate(brief_slides, start=1):
            data = slide.get("data") or {}
            eyebrow = str(data.get("eyebrow") or "")
            component = str(slide.get("component") or "")
            page = {
                "index": index,
                "label": str(index),
                "title": _brief_slide_title(slide),
                "component": component,
                "role": _brief_role(index, len(brief_slides), component, eyebrow),
                "text_chars": _brief_text_chars(slide),
                "text": _brief_visible_text(slide)[:400],
                "notes": str(slide.get("notes") or ""),
            }
            claim = clean_text(data.get("lede") or data.get("statement") or "", 200)
            if claim:
                page["claim"] = claim
            if eyebrow:
                page["section"] = eyebrow
            fact_rows = [row for row in data.get("facts") or [] if isinstance(row, dict)]
            covers = [str(row.get("id")) for row in fact_rows
                      if str(row.get("id") or "") not in ("", "—")]
            if covers:
                page["covers"] = list(dict.fromkeys(covers))[:12]
            metrics = _metrics_from_rows(fact_rows)
            if metrics:
                page["metrics"] = metrics
            if "证据边界" in eyebrow or "证据边界" in page["title"]:
                page["boundary"] = True
                page["role"] = "appendix"
            pages.append(page)
    if slides is not None:
        _apply_measurements(pages, contract.get("measurements"))
    doc: Dict[str, Any] = {
        "schema": REVIEW_SCHEMA,
        "mode": "creative" if slides is not None else "brief",
        "deck_id": clean_text(brief.get("id") or "", 120),
        "title": clean_text(brief.get("title") or "", 160),
        "canvas": contract.get("canvas") or {"width": 1600, "height": 900},
        "pages": pages,
    }
    for key in ("type_scale", "anchors", "spine", "narrative"):
        if contract.get(key):
            doc[key] = contract[key]
    if response is None and not doc.get("spine"):
        spine = _brief_spine(brief, pages)
        if spine:
            doc["spine"] = spine
    return doc


def _apply_measurements(pages: List[Dict[str, Any]], measurements: Any) -> None:
    """Merge browser measurements (``window.__deckLayout``) into review pages.

    The shell can measure what static HTML cannot: actual content box, weighted
    body font size and overflow. Missing measurements stay missing — the
    reviewer then reports UNCHECKED instead of a PASS it did not earn.
    """
    if not isinstance(measurements, list):
        return
    rows = {int(row["index"]): row for row in measurements
            if isinstance(row, dict) and str(row.get("index") or "").isdigit()}
    for page in pages:
        row = rows.get(int(page["index"]))
        if not row:
            continue
        try:
            top, bottom = float(row["top"]), float(row["bottom"])
            left, right = float(row["left"]), float(row["right"])
        except (KeyError, TypeError, ValueError):
            top = bottom = left = right = None
        if None not in (top, bottom, left, right):
            if right > left and bottom > top:
                page["geometry"] = {"x": round(left, 4), "y": round(top, 4),
                                    "w": round(right - left, 4), "h": round(bottom - top, 4)}
        font = row.get("body_font_px")
        if isinstance(font, (int, float)) and font > 0:
            page["body_font_px"] = int(round(float(font)))
        theme = str(row.get("theme") or "").lower()
        if theme in ("light", "dark"):
            page["theme"] = theme
        items = row.get("items")
        if isinstance(items, int) and not isinstance(items, bool) and items > 0:
            page["items"] = items
        if row.get("overflow") is True:
            page["overflow"] = True
        label = row.get("label")
        if isinstance(label, str) and label.strip():
            page["label"] = label.strip()[:12]
        blocks = row.get("blocks")
        if isinstance(blocks, list):
            page["blocks"] = [block for block in blocks
                              if isinstance(block, dict) and isinstance(block.get("rect"), dict)][:60]
        for key in ("footer_top", "card_gap", "empty_blocks", "broken_media"):
            if row.get(key) is not None:
                page[key] = row[key]
        regions = row.get("regions")
        if isinstance(regions, dict):
            page["regions"] = {name: value for name, value in regions.items()
                               if isinstance(value, dict)}


def _stable_finding_id(finding: Dict[str, Any], index: int = 0) -> str:
    """Give every finding a stable id even when an older shared layer omits it."""
    code = str(finding.get("code") or "finding")
    seed = "|".join(str(finding.get(key) or "") for key in
                    ("code", "page", "page_label", "detail", "claimed", "rendered"))
    return "%s@deck#%s" % (code, hashlib.sha1((seed + "|" + str(index)).encode("utf-8")).hexdigest()[:8])


def _stabilize_findings(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict):
            continue
        row = dict(finding)
        if not str(row.get("id") or "").strip():
            row["id"] = _stable_finding_id(row, index)
        rows.append(row)
    return rows


def _local_text_collisions(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A small collision fallback for shared layers that predate block review."""
    findings: List[Dict[str, Any]] = []
    for page in doc.get("pages") or []:
        if not isinstance(page, dict):
            continue
        blocks = [block for block in page.get("blocks") or []
                  if isinstance(block, dict) and isinstance(block.get("rect"), dict)
                  and str(block.get("role") or "text") != "decoration"]
        for left_index in range(len(blocks)):
            left = blocks[left_index]
            lr = left.get("rect") or {}
            for right_index in range(left_index + 1, len(blocks)):
                right = blocks[right_index]
                rr = right.get("rect") or {}
                try:
                    lx, ly = float(lr.get("x")), float(lr.get("y"))
                    lw, lh = float(lr.get("w")), float(lr.get("h"))
                    rx, ry = float(rr.get("x")), float(rr.get("y"))
                    rw, rh = float(rr.get("w")), float(rr.get("h"))
                except (TypeError, ValueError):
                    continue
                overlap_w = max(0.0, min(lx + lw, rx + rw) - max(lx, rx))
                overlap_h = max(0.0, min(ly + lh, ry + rh) - max(ly, ry))
                overlap = overlap_w * overlap_h
                smaller = min(lw * lh, rw * rh)
                if smaller <= 0 or overlap < smaller * 0.35:
                    continue
                findings.append({
                    "code": "text_collision",
                    "severity": "error",
                    "page": page.get("index"),
                    "page_label": page.get("label") or str(page.get("index") or ""),
                    "detail": "两块文字互相压住：%s / %s" % (
                        str(left.get("text") or "")[:24], str(right.get("text") or "")[:24]),
                })
    return findings


def _local_discharge(findings: List[Dict[str, Any]],
                     waivers: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fallback for older shared layers: match waivers by stable finding id."""
    errors = [row for row in findings if str(row.get("severity")) == "error"]
    waived: List[Dict[str, Any]] = []
    outstanding: List[Dict[str, Any]] = []
    for finding in errors:
        match = next((row for row in waivers
                      if str(row.get("id") or "") == str(finding.get("id") or "")
                      and str(row.get("reason") or "").strip()), None)
        if match:
            waived.append(dict(finding, reason=str(match.get("reason") or "")))
        else:
            outstanding.append(finding)
    return {
        "outstanding": outstanding,
        "waived": waived,
        "counts": {"error": len(errors), "waived": len(waived),
                   "outstanding": len(outstanding)},
    }


def run_deck_review(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Run the shared reviewer; when the shared layer is absent, say so plainly."""
    module = knowledge.shared_deck()
    if module is None:
        return {
            "schema": REVIEW_SCHEMA,
            "status": "unavailable",
            "ok": None,
            "verdict": "UNCHECKED",
            "reason": "ovo_content.deck 不可导入；只跑了本地密度与重复检查",
            "findings": [],
            "counts": {"error": 0, "warning": 0},
        }
    try:
        result = module.review(doc)
    except Exception as exc:  # noqa: BLE001 - 共享层异常不能变成「已通过」
        return {
            "schema": REVIEW_SCHEMA,
            "status": "error",
            "ok": None,
            "verdict": "INDETERMINATE",
            "reason": f"{type(exc).__name__}: {exc}",
            "findings": [],
            "counts": {"error": 0, "warning": 0},
        }
    result["status"] = "reviewed"
    findings = list(result.get("findings") or [])
    if not any(str(row.get("code")) == "text_collision" for row in findings
               if isinstance(row, dict)):
        findings.extend(_local_text_collisions(doc))
    result["findings"] = _stabilize_findings(findings)
    return result


def enforce_deck_review(review_doc: Dict[str, Any],
                        response: Dict[str, Any]) -> Dict[str, Any]:
    """Review a host submission and refuse mechanically provable defects.

    A host may still ship a deck with an acknowledged defect, but each error
    must be named: ``audit_waivers`` is a list of ``{id, reason}`` matching the
    finding ids in the review. A blanket ``audit_acknowledgement`` string is
    still accepted for compatibility and recorded as such, never as a pass.
    The shared layer being absent is not a defect — it returns UNCHECKED and
    does not block.
    """
    review = run_deck_review(review_doc)
    acknowledgement = clean_text(response.get("audit_acknowledgement") or "", 240)
    waivers = [row for row in response.get("audit_waivers") or []
               if isinstance(row, dict)]
    discharge = None
    if review.get("verdict") == "FAIL":
        shared = knowledge.shared_deck()
        if shared is not None and callable(getattr(shared, "discharge", None)):
            discharge = shared.discharge(review.get("findings") or [], waivers)
        else:
            discharge = _local_discharge(review.get("findings") or [], waivers)
        outstanding = (discharge or {}).get("outstanding") or []
        if outstanding and not acknowledgement:
            raise ValueError(
                "deck 未通过版式与对账检查：%s；修好后重提；确需放行时逐条在 "
                "response.audit_waivers 写 {id, reason}，或整体在 "
                "audit_acknowledgement 写明理由"
                % "；".join("p%s %s [%s]" % (item.get("page_label") or item.get("page") or "-",
                                              item.get("detail"), item.get("id"))
                           for item in outstanding[:4]))
        if acknowledgement:
            review["waiver_mode"] = "blanket"
        elif not outstanding:
            review["waiver_mode"] = "all_waived"
    review["acknowledgement"] = acknowledgement
    if discharge is not None:
        review["discharge"] = discharge
    return review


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
        f"- 项目：{source.get('project_id')}｜草稿：{source.get('draft_id')}｜复核结果："
        + {"PASS": "通过", "PASS_WITH_GAP": "通过，有未覆盖缺口", "FAIL": "未通过", "UNREVIEWED": "未复核"}.get(
            str(source.get("review_verdict") or ""), str(source.get("review_verdict") or "未复核"))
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


def _creative_shell(title: str, css: str, slides: List[Dict[str, Any]],
                    canvas: Dict[str, Any], theme: str = "executive-editorial",
                    themes_css: str = "") -> str:
    """A fixed 16:9 stage: centered, scaled to fit, one page at a time.

    The previous shell used ``min-height:100vh`` per slide, so page geometry
    depended on the viewport and any absolutely positioned content drifted.
    This one owns the stage: the canvas never reflows, and the host's page
    markup sits inside a bounded box.

    When My Voice is installed, ``themes_css`` carries its named theme tokens;
    otherwise the CSS falls back to neutral dark values. The shell is a host
    fallback, not a second design system.
    """
    from html import escape

    width = int(canvas.get("width") or 1600)
    height = int(canvas.get("height") or 900)
    theme = str(theme or "executive-editorial")
    sections = "\n".join(
        '<section class="slide" data-index="%d" data-page-label="%s"%s aria-label="%s">%s</section>'
        % (index,
           escape(str(slide.get("label") or index), quote=True),
           ' data-theme="%s"' % escape(str(slide.get("theme") or theme)) if slide.get("theme") else "",
           escape(str(slide.get("title") or "Slide %d" % index), quote=True),
           slide["html"])
        for index, slide in enumerate(slides, start=1))
    shell = """<!doctype html><html lang="zh" data-theme="@@THEME@@"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>@@TITLE@@</title>
<style>
@@THEMES_CSS@@
html,body{margin:0;height:100%;background:#0d0f0e;color:var(--ink,#f5f3ec);font-family:system-ui,-apple-system,"PingFang SC",sans-serif;overflow:hidden}
.deck-stage{position:absolute;left:50%;top:50%;width:@@WIDTH@@px;height:@@HEIGHT@@px;transform:translate(-50%,-50%) scale(var(--deck-zoom,1));transform-origin:center center;background:var(--bg,#0d0f0e);overflow:hidden}
.slide{position:absolute;inset:0;box-sizing:border-box;overflow:hidden;padding:64px 72px;display:none;background:var(--bg,#0d0f0e);color:var(--ink,#f5f3ec)}
.slide[data-active="true"]{display:block}
.slide[data-theme="light"]{background:#f4f2eb;color:#191e1b}
.slide[data-theme="dark"]{background:#0d0f0e;color:#f5f3ec}
.deck-counter{position:fixed;right:18px;bottom:14px;font:12px/1 ui-monospace,monospace;color:#8a918c;pointer-events:none}
@@CSS@@
@page{size:@@WIDTH@@px @@HEIGHT@@px;margin:0}
@media print{html,body{overflow:visible;background:#fff}.deck-stage{position:static;transform:none;width:auto;height:auto}.slide{display:block!important;position:relative;inset:auto;width:@@WIDTH@@px;height:@@HEIGHT@@px;page-break-after:always}.deck-counter{display:none}}
</style>
</head><body>
<div class="deck-stage" id="deck-stage">
@@SLIDES@@
</div>
<div class="deck-counter" aria-hidden="true">1 / @@TOTAL@@</div>
<script>
(function(){
  var stage=document.getElementById('deck-stage');
  var slides=[].slice.call(stage.querySelectorAll('.slide'));
  var total=slides.length,current=0;
  function fit(){
    var scale=Math.min(window.innerWidth/@@WIDTH@@,window.innerHeight/@@HEIGHT@@);
    document.documentElement.style.setProperty('--deck-zoom',String(scale));
  }
  function show(next){
    current=Math.max(0,Math.min(total-1,next));
    slides.forEach(function(slide,index){slide.setAttribute('data-active',index===current?'true':'false');});
    var counter=document.querySelector('.deck-counter');
    if(counter){counter.textContent=(current+1)+' / '+total;}
    try{history.replaceState(null,'',current?'#p='+(current+1):location.pathname+location.search);}catch(error){}
  }
  window.addEventListener('resize',fit);fit();
  window.addEventListener('keydown',function(event){
    var key=event.key;
    if(key==='ArrowRight'||key==='PageDown'||key===' '){event.preventDefault();show(current+1);}
    else if(key==='ArrowLeft'||key==='PageUp'){event.preventDefault();show(current-1);}
    else if(key==='Home'){show(0);}
    else if(key==='End'){show(total-1);}
  });
  var match=/p=(\\d+)/.exec(location.hash);
  show(match?parseInt(match[1],10)-1:0);
  function contentRows(root,box){
    var rows=[];
    var elements=root.querySelectorAll('*');
    for(var i=0;i<elements.length;i++){
      var element=elements[i];
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.grid-bg')){continue;}
      var style=window.getComputedStyle(element);
      if(style.display==='none'||style.visibility==='hidden'){continue;}
      var rect=element.getBoundingClientRect();
      if(rect.width*rect.height<=0){continue;}
      var hasText=false;
      for(var node=element.firstChild;node;node=node.nextSibling){
        if(node.nodeType===3&&node.textContent.trim()){hasText=true;break;}
      }
      var media=element.tagName==='IMG'||element.tagName==='SVG'||element.tagName==='CANVAS'||element.tagName==='VIDEO';
      if(!hasText&&!media){continue;}
      rows.push({element:element,rect:rect,hasText:hasText,media:media,
                 font:parseFloat(style.fontSize),
                 chars:hasText?element.textContent.replace(/\s/g,'').length:0});
    }
    return rows;
  }
  function medianFont(rows){
    var fonts=rows.filter(function(row){return row.hasText&&row.chars;})
                   .map(function(row){return [row.font,row.chars];})
                   .sort(function(a,b){return a[0]-b[0];});
    var total=0;fonts.forEach(function(row){total+=row[1];});
    if(!total){return null;}
    var acc=0;
    for(var i=0;i<fonts.length;i++){acc+=fonts[i][1];if(acc>=total/2){return +fonts[i][0].toFixed(1);}}
    return null;
  }
  function unionBox(rows,box){
    if(!rows.length){return null;}
    var top=Infinity,left=Infinity,bottom=-Infinity,right=-Infinity;
    rows.forEach(function(row){
      top=Math.min(top,row.rect.top-box.top);left=Math.min(left,row.rect.left-box.left);
      bottom=Math.max(bottom,row.rect.bottom-box.top);right=Math.max(right,row.rect.right-box.left);
    });
    return {top:top,left:left,bottom:bottom,right:right};
  }
  function region(rows,box,height,width){
    var shape=unionBox(rows,box);
    if(!shape){return {chars:0,body_font_px:null,top:null,bottom:null,height:null};}
    return {
      chars:rows.reduce(function(sum,row){return sum+row.chars;},0),
      body_font_px:medianFont(rows),
      top:+(shape.top/height).toFixed(3),
      bottom:+(shape.bottom/height).toFixed(3),
      height:+((shape.bottom-shape.top)/height).toFixed(3)
    };
  }
  function cardGap(slide){
    var candidates=[],elements=slide.querySelectorAll('*');
    for(var i=0;i<elements.length;i++){
      var element=elements[i];
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.grid-bg')){continue;}
      var style=window.getComputedStyle(element);
      if(style.display==='none'||style.visibility==='hidden'){continue;}
      var rect=element.getBoundingClientRect();
      if(rect.width<140||rect.height<120){continue;}
      var borders=0;
      ['Top','Right','Bottom','Left'].forEach(function(side){
        if(parseFloat(style['border'+side+'Width'])){borders+=1;}
      });
      var filled=style.backgroundColor&&style.backgroundColor!=='rgba(0, 0, 0, 0)'&&style.backgroundColor!=='transparent';
      if(borders<2&&!filled){continue;}
      candidates.push({element:element,rect:rect,inner:contentRows(element,rect)});
    }
    var deepest=candidates.filter(function(candidate){
      return !candidates.some(function(other){
        return other!==candidate&&candidate.element.contains(other.element);
      });
    });
    var largest=0,emptyBlocks=0;
    deepest.forEach(function(candidate){
      if(!candidate.inner.length){
        var pseudo=window.getComputedStyle(candidate.element,'::before').content;
        if(!pseudo||pseudo==='none'||pseudo==='normal'||pseudo==='""'){emptyBlocks+=1;}
        return;
      }
      var bands=candidate.inner.map(function(row){
        return [row.rect.top-candidate.rect.top,row.rect.bottom-candidate.rect.top];
      }).sort(function(a,b){return a[0]-b[0];});
      var gap=0,end=bands[0][1];
      for(var j=1;j<bands.length;j++){
        if(bands[j][0]>end){gap=Math.max(gap,bands[j][0]-end);}
        end=Math.max(end,bands[j][1]);
      }
      largest=Math.max(largest,gap/(candidate.rect.height||1));
    });
    return {gap:+largest.toFixed(2),empty:emptyBlocks};
  }
  function slideTheme(slide){
    var declared=(slide.getAttribute('data-theme')||'').toLowerCase();
    if(declared==='light'||declared==='dark'){return declared;}
    var background=window.getComputedStyle(slide).backgroundColor||'';
    var rgb=/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/.exec(background);
    if(!rgb){return null;}
    var luminance=0.2126*Number(rgb[1])+0.7152*Number(rgb[2])+0.0722*Number(rgb[3]);
    return luminance>140?'light':'dark';
  }
  function countItems(slide){
    var marked=slide.querySelectorAll('[data-deck-item]');
    if(marked.length){return marked.length;}
    var groups=slide.querySelectorAll('[data-deck-items]');
    var best=0;
    for(var i=0;i<groups.length;i++){
      var count=0;
      for(var node=groups[i].firstElementChild;node;node=node.nextElementSibling){
        if(node.nodeType!==1){continue;}
        var style=window.getComputedStyle(node);
        if(style.display==='none'||style.visibility==='hidden'){continue;}
        var rect=node.getBoundingClientRect();
        if(rect.width<40||rect.height<30){continue;}
        if((node.textContent||'').replace(/\\s/g,'')||node.querySelector('img,svg,canvas,video')){count+=1;}
      }
      if(count>best){best=count;}
    }
    return best>=2?best:null;
  }
  function pageLabel(slide,index){
    var declared=(slide.getAttribute('data-page-label')||'').replace(/\\s+/g,' ').trim();
    if(declared){return declared.slice(0,12);}
    return String(index+1);
  }
  function blockRole(element){
    if(element.closest('.chrome-bottom,footer,.footer')){return 'footer';}
    if(element.closest('.chrome-top')){return 'chrome';}
    if(element.closest('.deck-counter,.grid-bg')){return 'decoration';}
    return 'text';
  }
  // 读者报的是「左下角两块字压住了」；只有把文字块的位置量出来，
  // 审查器才能算重叠，而不是只看整页并集是否出画布。
  function chromeBlocks(slide,box,width,height){
    var out=[], seen=[];
    var groups=[['.chrome-bottom,footer,.footer','footer'],['.chrome-top','chrome']];
    for(var g=0;g<groups.length;g++){
      var nodes=slide.querySelectorAll(groups[g][0]);
      for(var i=0;i<nodes.length;i++){
        var node=nodes[i];
        if(seen.indexOf(node)>=0){continue;}
        seen.push(node);
        var text=(node.textContent||'').replace(/\\s+/g,' ').trim();
        if(!text){continue;}
        var rect=node.getBoundingClientRect();
        if(rect.width*rect.height<=0){continue;}
        out.push({role:groups[g][1],text:text.slice(0,40),font:null,parent:-1,
          rect:{x:+((rect.left-box.left)/width).toFixed(4),
                y:+((rect.top-box.top)/height).toFixed(4),
                w:+(rect.width/width).toFixed(4),
                h:+(rect.height/height).toFixed(4)}});
      }
    }
    return out;
  }
  function textBlocks(slide,box,width,height){
    var rows=contentRows(slide,box), elements=[], blocks=[];
    for(var i=0;i<rows.length;i++){elements.push(rows[i].element);}
    for(var i=0;i<rows.length&&blocks.length<60;i++){
      var row=rows[i];
      if(!row.hasText){continue;}
      var display=window.getComputedStyle(row.element).display;
      if(display==='inline'||display==='contents'){continue;}
      var role=blockRole(row.element);
      if(role==='decoration'){continue;}
      var parent=-1;
      for(var node=row.element.parentElement;node;node=node.parentElement){
        var at=elements.indexOf(node);
        if(at>=0){parent=at;break;}
      }
      blocks.push({
        role:role,
        text:(row.element.textContent||'').replace(/\\s+/g,' ').trim().slice(0,40),
        font:row.font||null,
        parent:parent,
        rect:{
          x:+((row.rect.left-box.left)/width).toFixed(4),
          y:+((row.rect.top-box.top)/height).toFixed(4),
          w:+(row.rect.width/width).toFixed(4),
          h:+(row.rect.height/height).toFixed(4)
        }
      });
    }
    return blocks.concat(chromeBlocks(slide,box,width,height));
  }
  function measure(){
    var layout=[];
    slides.forEach(function(slide,index){
      var previous=slide.style.display;
      slide.style.display='block';
      var box=slide.getBoundingClientRect();
      var height=box.height||1,width=box.width||1;
      var rows=contentRows(slide,box);
      var frame=unionBox(rows,box);
      var footer=slide.querySelector('.chrome-bottom,footer,.footer');
      var footerTop=null;
      if(footer){
        var footerRect=footer.getBoundingClientRect();
        var footerOffset=footerRect.top-box.top;
        if(footerOffset>height*0.6&&footerOffset<=height){footerTop=+(footerOffset/height).toFixed(3);}
      }
      var midX=box.left+width/2,midY=box.top+height/2;
      var leftRows=rows.filter(function(row){return (row.rect.left+row.rect.right)/2<midX;});
      var rightRows=rows.filter(function(row){return (row.rect.left+row.rect.right)/2>=midX;});
      var topRows=rows.filter(function(row){return (row.rect.top+row.rect.bottom)/2<midY;});
      var bottomRows=rows.filter(function(row){return (row.rect.top+row.rect.bottom)/2>=midY;});
      var cards=cardGap(slide);
      var broken=0;
      slide.querySelectorAll('img').forEach(function(image){
        if(image.complete&&image.naturalWidth===0){broken+=1;}
      });
      var overflowed=slide.scrollHeight>slide.clientHeight+2;
      // 文字块必须在页面还可见时量；display 恢复成 none 后再量，全部是 0。
      var pageBlocks=textBlocks(slide,box,width,height);
      slide.style.display=previous;
      layout.push({
        index:index+1,
        label:pageLabel(slide,index),
        theme:slideTheme(slide),
        items:countItems(slide),
        top:frame?+(frame.top/height).toFixed(3):null,
        bottom:frame?+(frame.bottom/height).toFixed(3):null,
        left:frame?+(frame.left/width).toFixed(3):null,
        right:frame?+(frame.right/width).toFixed(3):null,
        body_font_px:medianFont(rows),
        overflow:overflowed,
        footer_top:footerTop,
        regions:{left:region(leftRows,box,height,width),right:region(rightRows,box,height,width)},
        top_chars:topRows.reduce(function(sum,row){return sum+row.chars;},0),
        bottom_chars:bottomRows.reduce(function(sum,row){return sum+row.chars;},0),
        card_gap:cards.gap,
        empty_blocks:cards.empty,
        broken_media:broken,
        blocks:pageBlocks
      });
    });
    window.__deckLayout=layout;
    try{document.documentElement.setAttribute('data-deck-layout',JSON.stringify(layout));}catch(error){}
    var overflow=layout.filter(function(row){return row.overflow;}).map(function(row){return row.index;});
    if(overflow.length){
      document.documentElement.setAttribute('data-deck-overflow',overflow.join(','));
      if(typeof console!=='undefined'){console.warn('Folovo deck: pages overflow '+overflow.join(','));}
    }
    if(window.location.search.indexOf('audit=1')>=0&&typeof console!=='undefined'&&console.table){console.table(layout);}
  }
  measure();
  window.addEventListener('load',measure);
  if(document.fonts&&document.fonts.ready&&document.fonts.ready.then){document.fonts.ready.then(measure);}
})();
</script>
</body></html>"""
    for token, value in (("@@TITLE@@", escape(title or "Folovo Creative Deck")),
                         ("@@WIDTH@@", str(width)), ("@@HEIGHT@@", str(height)),
                         ("@@THEME@@", escape(theme)), ("@@THEMES_CSS@@", themes_css),
                         ("@@CSS@@", css), ("@@SLIDES@@", sections),
                         ("@@TOTAL@@", str(len(slides)))):
        shell = shell.replace(token, value)
    return shell


def _creative_brief_for_renderer(brief: Dict[str, Any],
                                  slides: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One brief for all three page modes; custom pages stay host-authored."""
    rows = []
    mixed = False
    for slide in slides:
        component = str(slide.get("component") or "").strip()
        mode = str(slide.get("mode") or "").strip().lower()
        if component:
            page_mode = "composition" if mode in ("composition", "compose", "组合") else "standard"
            mixed = mixed or page_mode != "custom"
            row = {"mode": page_mode, "component": component,
                   "data": slide.get("data") if isinstance(slide.get("data"), dict) else {}}
            if slide.get("theme"):
                row["theme"] = str(slide["theme"])
            if isinstance(slide.get("style"), dict):
                row["style"] = slide["style"]
            if slide.get("css"):
                row["css"] = str(slide.get("css"))
            rows.append(row)
        else:
            rows.append({"mode": "custom", "html": str(slide.get("html") or ""),
                         "css": str(slide.get("css") or ""),
                         "theme": str(slide.get("theme") or "")})
    if mixed:
        return {
            "schema": "my-voice.deck-brief/1",
            "id": str(brief.get("id") or "folovo-creative"),
            "title": str(brief.get("title") or "Folovo Creative Deck"),
            "subtitle": str(brief.get("subtitle") or ""),
            "theme": str(brief.get("theme") or "dark"),
            "brand": "FOLOVO / DECK",
            "slides": rows,
        }
    return {
        "schema": "my-voice.creative-brief/1",
        "title": str(brief.get("title") or "Folovo Creative Deck"),
        "theme": str(brief.get("theme") or "dark"),
        "slides": [{"html": row["html"], "theme": row.get("theme") or "dark",
                    "css": row.get("css") or ""} for row in rows],
    }


def _render_creative_with_myvoice(brief: Dict[str, Any], slides: List[Dict[str, Any]],
                                  package: Path) -> Dict[str, Any]:
    """Render creative pages through the My Voice document_renderer, if available."""
    for value in [brief.get("theme")] + [slide.get("theme") for slide in slides]:
        theme = design_mod.normalize_theme(str(value or ""))
        if theme and theme not in design_mod.THEMES:
            raise ValueError("theme must be one of %s (or light/dark)"
                             % ", ".join(design_mod.THEMES))
    renderer = document_renderer()
    if not renderer.get("available"):
        return {"ok": False, "reason": str(renderer.get("reason") or "renderer_missing")}
    render_brief = _creative_brief_for_renderer(brief, slides)
    staging = Path(tempfile.mkdtemp(prefix=".creative-render-", dir=str(package)))
    staged_brief = staging / "creative-brief.json"
    staged_html = staging / "deck.html"
    staged_manifest = staging / "render-manifest.json"
    staged_brief.write_text(json.dumps(render_brief, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    executables = [row for row in (renderer.get("executables") or []) if isinstance(row, dict)]
    selected = None
    if str(render_brief.get("schema") or "") == "my-voice.creative-brief/1":
        selected = next((row for row in executables
                         if str(row.get("path") or "").endswith("render_creative.py")), None)
    selected = selected or (executables[0] if executables else {})
    executable = str(selected.get("path") or "")
    if not executable:
        shutil.rmtree(staging, ignore_errors=True)
        return {"ok": False, "reason": "renderer_executable_missing"}
    cmd = [sys.executable, executable, "--brief", str(staged_brief),
           "--out", str(staged_html), "--manifest-out", str(staged_manifest), "--json"]
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Voice renderer 180 秒内未返回；创意稿未发布")
    if completed.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Voice renderer 失败：%s"
                         % (completed.stderr or completed.stdout or "unknown error")[-800:])
    error = _executable_change_error(renderer, selected)
    if error:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(error)
    if not staged_html.is_file() or staged_html.stat().st_size <= 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Voice renderer 返回成功但没有生成本次 HTML")
    if not staged_manifest.is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Voice renderer 返回成功但没有生成 render-manifest.json")
    try:
        rendered_manifest = json.loads(staged_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("render-manifest.json 无效：%s" % exc)
    if int(rendered_manifest.get("slide_count") or 0) != len(slides):
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("render-manifest.json 页数与提交不一致")
    page_modes = [
        "custom" if not slide.get("component")
        else ("composition" if str(slide.get("mode") or "").strip().lower()
              in ("composition", "compose", "组合") else "standard")
        for slide in slides
    ]
    rendered_manifest = dict(rendered_manifest, page_modes=page_modes)
    html_path = package / "deck.html"
    manifest_path = package / "render-manifest.json"
    shutil.move(str(staged_html), str(html_path))
    rendered_manifest = dict(rendered_manifest, html=str(html_path.resolve()))
    staged_manifest.write_text(json.dumps(rendered_manifest, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    shutil.move(str(staged_manifest), str(manifest_path))
    shutil.rmtree(staging, ignore_errors=True)
    return {
        "ok": True,
        "html": str(html_path),
        "render_manifest": str(manifest_path),
        "rendered_manifest": rendered_manifest,
        "renderer_identity": renderer_identity(renderer, selected),
        "page_modes": page_modes,
    }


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
    metric_binding = factcheck.check_metric_bindings(
        (brief.get("material") or {}).get("facts") or [], visible)
    if metric_binding["findings"]:
        raise ValueError("creative deck binds numbers to the wrong metric: %s" %
                         "; ".join(metric_binding["blockers"]))
    review_doc = build_review_document(brief, response=response, slides=slides)
    deck_review = enforce_deck_review(review_doc, response)
    acknowledgement = deck_review.get("acknowledgement") or ""
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    # 审查文档与结论一起留档：换机器重放时，看到的规则和当时的声明是一样的。
    review_path = package / "deck-review.json"
    review_path.write_text(json.dumps(
        {"document": review_doc, "result": deck_review,
         "acknowledgement": acknowledgement}, ensure_ascii=False, indent=2), encoding="utf-8")
    # 创意规划随稿件一起留档：谁按哪版模块、哪些字段是宿主写的、哪些仍然空着。
    plan_path = package / "creative-plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    plan_digest = "sha256:" + hashlib.sha256(
        json.dumps(plan, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    qa = dict(plan.get("visual_qa_contract") or {})
    mechanical = [dict(row) for row in qa.get("mechanical") or []]
    for row in mechanical:
        if row.get("check") == "numbers_traceable":
            row["status"] = ("passed" if metric_binding["status"] == "checked"
                             else "passed_existence_only")
            row["detail"] = metric_binding["detail"]
            row["metric_binding"] = {
                "status": metric_binding["status"],
                "structured_facts": metric_binding["structured_facts"],
                "checked": metric_binding["checked"],
            }
    qa["mechanical"] = mechanical
    qa["metric_binding"] = {
        "status": metric_binding["status"],
        "structured_facts": metric_binding["structured_facts"],
        "checked": metric_binding["checked"],
        "detail": metric_binding["detail"],
    }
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
    canvas = review_doc.get("canvas") or {"width": 1600, "height": 900}
    render_result = _render_creative_with_myvoice(brief, slides, package)
    if render_result.get("ok"):
        html_path = Path(render_result["html"])
        renderer_name = "my-voice"
    else:
        themes_css = ""
        home = myvoice_home()
        if home:
            try:
                themes_css = (Path(home) / "assets" / "themes.css").read_text(encoding="utf-8")
            except OSError:
                themes_css = ""
        html = _creative_shell(
            str(brief.get("title") or "Folovo Creative Deck"), css, slides, canvas,
            theme=str(brief.get("theme") or "executive-editorial"),
            themes_css=themes_css,
        )
        html_path = package / "deck.html"
        html_path.write_text(html, encoding="utf-8")
        renderer_name = "host"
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
        "metric_binding": qa.get("metric_binding"),
        "deck_review": {"path": str(review_path),
                        "verdict": deck_review.get("verdict"),
                        "status": deck_review.get("status"),
                        "counts": deck_review.get("counts"),
                        "unchecked": deck_review.get("unchecked") or [],
                        "acknowledgement": acknowledgement},
        "renderer": renderer_name, "generated_at": iso(now_utc()),
        "boundary": "宿主已生成实际 HTML；视觉质量、事实复核和负责人签核仍是独立验收",
    }
    if render_result.get("ok"):
        manifest["renderer_identity"] = render_result.get("renderer_identity")
        manifest["render_manifest"] = render_result.get("render_manifest")
        manifest["page_modes"] = render_result.get("page_modes") or []
    else:
        manifest["renderer_reason"] = str(render_result.get("reason") or "")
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
                           "html": str(html_path), "status": "pending_visual_qa",
                           "renderer": renderer_name})
    return {"ok": True, "project_id": project_id, "draft_id": draft_id,
            "package": str(package), "brief": str(brief_path), "notes": str(notes_path),
            "html": str(html_path), "manifest": str(manifest_path), "plan": str(plan_path),
            "renderer": renderer_name, "slides": len(slides), "design_tier": "creative",
            "creative_status": "pending_visual_qa", "visual_qa": "required",
            "open_fields": checked.get("open_fields") or [],
            "deck_review": deck_review, "deck_review_path": str(review_path),
            "audit_hint": ("" if deck_review.get("verdict") != "UNCHECKED" else
                           "版式审查未完成：缺 %s。用浏览器打开 deck.html 后读取 window.__deckLayout，"
                           "作为 deck.measurements 重新提交，字号与版心才会被判定。"
                           % ", ".join(deck_review.get("unchecked") or [])),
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


def _executable_change_error(renderer: Dict[str, Any],
                             expected: Optional[Dict[str, Any]] = None) -> str:
    expected = expected or (renderer.get("executables") or [{}])[0]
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
    layout_audit = audit_brief(brief)
    deck_review = run_deck_review(build_review_document(brief))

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
        "layout_audit": layout_audit,
        "deck_review": deck_review,
        # 每个检查器各报各的：语言/边界 0 错误不等于版式通过。
        "verification": {
            "deck_review": {
                "verdict": deck_review.get("verdict"),
                "counts": deck_review.get("counts"),
                "unchecked": deck_review.get("unchecked") or [],
            },
            "layout_audit": {
                "issues": layout_audit.get("count", 0),
                "kinds": sorted({str(row.get("kind")) for row in layout_audit.get("issues") or []}),
            },
            "not_covered": ["事实真实性", "视觉审美", "外部采用"],
            "note": "这两项只覆盖版式与对账；语言与证据边界另跑 ovo_content language/boundary",
        },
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
        "layout_audit": layout_audit,
        "deck_review": deck_review,
        "verification": result.get("verification"),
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
