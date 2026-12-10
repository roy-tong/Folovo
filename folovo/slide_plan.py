"""IR → slide page plan for deck briefs and ``ovo.deck-review/1`` documents.

The brief is built from the approved draft and the evidence ledger; it never
re-parses Markdown and never invents a fact. Rendering lives in ``deck_render``
and the shared review in ``deck_audit``.
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import creative as creative_mod
from . import design as design_mod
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

