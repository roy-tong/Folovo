from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional

from . import knowledge, models, projects, research, routing, store

BUSINESS_RULES = (
    "写作要求：先写谁做什么，再写业务结果；一个句子讲清一层关系。"
    "删掉赋能、助力、打造、闭环、抓手、全链路、端到端、生态、护城河、无缝、一站式、强大、领先等空话；"
    "不用“基于X通过Y实现Z”“对于…而言”“在…方面”“进行了…”“实现了…的提升”；"
    "标题写判断不写主题；同一个限制只写在最后一段，不在每节重复。"
    "Business-language rules: name who does what and the business result; remove empower, leverage, seamless, "
    "robust, end-to-end, closed loop and best-in-class; avoid nominalizations and 'based on X through Y to achieve Z'; "
    "titles state a judgment, not a topic; state a limitation once at the end."
)

from . import telemetry as _telemetry
from .normalize import clean_text, iso, now_utc
from .platforms import adapt_fallback, fit, load_profiles, title_of
from .projects import (
    load_project,
    read_json,
    read_jsonl,
    save_project,
    write_json,
    write_jsonl,
)


def load_context(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    return {
        "project": project,
        "items": read_jsonl(project_id, "items.jsonl"),
        "facts": read_jsonl(project_id, "facts.jsonl"),
        "entities": read_json(project_id, "entities.json", []),
        "coverage": read_json(project_id, "coverage.json", {}),
        "topics": read_json(project_id, "topics.json", []),
    }


def _stamp(project: Dict[str, Any], artifact: Dict[str, Any]) -> Dict[str, Any]:
    artifact["host_context_revision"] = int(project.get("host_context_revision") or 0)
    return artifact


def _evidence_map(items: List[Dict[str, Any]], facts: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    mapping: Dict[str, Dict[str, Any]] = {}
    for item in items:
        eid = item.get("evidence_id")
        if eid:
            mapping[eid] = {
                "title": item.get("title", ""),
                "url": item.get("url") or item.get("url_page") or "",
                "summary": item.get("summary", ""),
                "statement": "",
            }
    for fact in facts:
        for eid in fact.get("evidence_ids", []):
            if eid not in mapping:
                mapping[eid] = {"title": fact.get("source_title", ""), "url": fact.get("source_url", ""), "summary": "", "statement": ""}
            mapping[eid]["statement"] = fact.get("statement", "")
    return mapping


def _topic_score(evidence_ids: List[str], coverage: Dict[str, Any]) -> int:
    score = 55 + min(30, len(evidence_ids) * 5)
    if not coverage.get("gaps"):
        score += 10
    if coverage.get("official_sources", 0) > 0:
        score += 5
    return min(95, score)


def _fallback_topics(context: Dict[str, Any], count: int = 5) -> List[Dict[str, Any]]:
    project = context["project"]
    items = context["items"]
    facts = context["facts"]
    entities = context["entities"]
    coverage = context["coverage"]
    seed = project.get("seed") or {}
    title = project.get("title") or seed.get("text") or "这个选题"
    entity = entities[0]["name"] if entities else ""
    evidence_pool = []
    for fact in facts:
        for eid in fact.get("evidence_ids", []):
            if eid and eid not in evidence_pool:
                evidence_pool.append(eid)
    if not evidence_pool:
        evidence_pool = [item.get("evidence_id") for item in items if item.get("evidence_id")]
    seed_text = clean_text(seed.get("text") or "", 120)
    non_seed_facts = [fact for fact in facts if fact.get("source_id") != "seed"]
    signal_facts = [
        fact for fact in non_seed_facts
        if re.search(r"\d|发布|宣布|超过|达到|增长|下降|融资|收购|定价|上线", fact.get("statement", ""))
    ]
    top_fact = next(
        (fact["statement"] for fact in signal_facts if len(fact.get("statement", "")) >= 20),
        next((fact["statement"] for fact in non_seed_facts if len(fact.get("statement", "")) >= 24),
             facts[0]["statement"] if facts else (items[0].get("summary", "") if items else "")),
    )
    gaps = coverage.get("gaps", [])
    candidates = [
        {
            "title": f"{title}：从 {len(items)} 条证据看，真正值得写的是什么",
            "thesis": top_fact or f"{title} 的关键不在表面事件，而在背后的机制。",
            "angle": "事件/证据复盘",
            "why_now": "已有足够材料，但多数报道停留在事实层",
        },
        {
            "title": f"{entity or title}的机会与风险：三个容易被忽略的信号",
            "thesis": f"{entity or title} 的公开叙事与证据之间存在落差。",
            "angle": "机会/风险对照",
            "why_now": "近期有新增事实，适合做阶段性判断",
        },
        {
            "title": f"数字背后的 {entity or title}：关键事实与边界",
            "thesis": "把数字放回上下文，结论会比标题更保守。",
            "angle": "数据/证据核对",
            "why_now": "数字传播快，但口径和边界常被忽略",
        },
        {
            "title": f"反方：{entity or title} 最容易被忽略的风险",
            "thesis": "主流叙事只讲收益，反方证据没有被充分讨论。",
            "angle": "反方/风险",
            "why_now": "风险信号已经出现，但还没进入主流讨论",
        },
        {
            "title": f"时间线：{title} 过去 30 天发生了什么",
            "thesis": "把事件放回时间线，才能看出转折点。",
            "angle": "时间线/复盘",
            "why_now": "多个节点已经发生，适合做一次整理",
        },
    ]
    topics: List[Dict[str, Any]] = []
    for index, candidate in enumerate(candidates[: max(3, count)], start=1):
        ids = evidence_pool[: min(5, len(evidence_pool))] or [f"E{index:02d}"]
        topics.append(
            {
                "id": f"T{index}",
                "project_id": project["id"],
                "title": clean_text(candidate["title"], 120),
                "thesis": clean_text(candidate["thesis"], 240),
                "angle": candidate["angle"],
                "audience": project.get("audience") or "AI 从业者与科技读者",
                "why_now": candidate["why_now"],
                "evidence_ids": ids,
                "gaps": gaps[:3],
                "risk": ["部分事实仍需原文核对"] if gaps else [],
                "score": _topic_score(ids, coverage),
                "status": "proposed",
            }
        )
    return topics


def _model_topics(context: Dict[str, Any], count: int) -> Optional[List[Dict[str, Any]]]:
    if not models.available():
        return None
    system = (
        "你是 Folovo 的选题编辑。只根据给定证据提出选题，不要引入外部事实。"
        "返回 JSON：{\"topics\":[{\"title\",\"thesis\",\"angle\",\"why_now\",\"evidence_ids\",\"gaps\",\"risk\",\"score\"}]}。"
        "每个选题至少引用 2 个 evidence_ids；没有证据的角度不要提。" + BUSINESS_RULES
    )
    user = json.dumps(
        {
            "seed": context["project"].get("seed"),
            "facts": context["facts"][:40],
            "entities": context["entities"],
            "coverage": context["coverage"],
            "count": count,
        },
        ensure_ascii=False,
    )
    data = models.call_json(system, user)
    topics = (data or {}).get("topics")
    if not isinstance(topics, list) or len(topics) < 3:
        return None
    result = []
    for index, topic in enumerate(topics[:count], start=1):
        if not isinstance(topic, dict) or not topic.get("title"):
            continue
        result.append(
            {
                "id": f"T{index}",
                "project_id": context["project"]["id"],
                "title": clean_text(topic.get("title"), 120),
                "thesis": clean_text(topic.get("thesis"), 240),
                "angle": clean_text(topic.get("angle"), 80),
                "audience": context["project"].get("audience") or "AI 从业者与科技读者",
                "why_now": clean_text(topic.get("why_now"), 120),
                "evidence_ids": topic.get("evidence_ids") or [],
                "gaps": topic.get("gaps") or [],
                "risk": topic.get("risk") or [],
                "score": int(topic.get("score") or 70),
                "status": "proposed",
            }
        )
    return result if len(result) >= 3 else None


def generate_topics(project_id: str, count: int = 5, use_model: bool = True) -> List[Dict[str, Any]]:
    context = load_context(project_id)
    if not context["items"]:
        raise ValueError("没有证据；先运行 folovo research " + project_id)
    gate_info = research.gate(project_id)
    if gate_info["blocked"]:
        raise ValueError(
            "证据不足，不能生成选题："
            + "；".join(gate_info["blockers"])
            + f"。先补证据，或运行 folovo accept-gap {project_id} --note '<原因>'"
        )
    topics = _model_topics(context, count) if use_model else None
    if not topics:
        topics = _fallback_topics(context, count)
    project = context["project"]
    for topic in topics:
        _stamp(project, topic)
    write_json(project_id, "topics.json", topics)
    project["status"] = "topics_ready"
    save_project(project)
    conn = store.connect(None)
    try:
        for topic in topics:
            conn.execute(
                "INSERT OR REPLACE INTO content_topics (project_id, topic_id, title, status, score, data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (project_id, topic["id"], topic["title"], topic.get("status", ""), topic.get("score", 0), json.dumps(topic, ensure_ascii=False)),
            )
        conn.commit()
    finally:
        conn.close()
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.topic.generated", task_id=projects.content_task_id(project_id),
                    details={"phase": "topics", "topic_count": len(topics),
                             "stage_id": "topics"})
    return topics


def select_topic(project_id: str, topic_id: str) -> Dict[str, Any]:
    topics = read_json(project_id, "topics.json", [])
    selected = next((topic for topic in topics if topic.get("id") == topic_id), None)
    if not selected:
        raise ValueError(f"topic not found: {topic_id}")
    projects.require_current_dependency(load_project(project_id), selected, "选题")
    for topic in topics:
        topic["status"] = "selected" if topic.get("id") == topic_id else "proposed"
    write_json(project_id, "topics.json", topics)
    project = load_project(project_id)
    project["selected_topic_id"] = topic_id
    project["status"] = "topic_selected"
    save_project(project)
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.topic.selected", task_id=projects.content_task_id(project_id),
                    details={"phase": "topic", "stage_id": "topic_selection"})
    return selected


def _fallback_outline(context: Dict[str, Any], topic: Dict[str, Any], sections: int = 5) -> Dict[str, Any]:
    facts = context["facts"]
    coverage = context["coverage"]
    evidence_ids = topic.get("evidence_ids") or [fact["evidence_ids"][0] for fact in facts[:5] if fact.get("evidence_ids")]
    facts_by_evidence = {}
    for fact in facts:
        for eid in fact.get("evidence_ids", []):
            facts_by_evidence.setdefault(eid, fact)
    selected_facts = [facts_by_evidence[eid] for eid in evidence_ids if eid in facts_by_evidence]
    selected_facts = [fact for fact in selected_facts if fact.get("source_id") != "seed"] + [fact for fact in selected_facts if fact.get("source_id") == "seed"]
    if not selected_facts:
        selected_facts = [fact for fact in facts if fact.get("source_id") != "seed"] + [fact for fact in facts if fact.get("source_id") == "seed"]
    length = int((context["project"].get("constraints") or {}).get("length") or 3000)
    targets = max(300, length // max(3, sections))
    headings = [
        ("为什么现在值得看", "建立时效性和阅读动机"),
        ("发生了什么", "把关键事实按时间/因果排开"),
        ("为什么会这样", "解释机制、参与方和约束"),
        ("影响、反方与未知", "写清谁受影响、反方证据和缺口"),
        ("结论：可带走的判断", "给出边界内的判断和下一步"),
    ]
    outline_sections = []
    for index, (heading, purpose) in enumerate(headings[:sections]):
        start = index * 2
        group = selected_facts[start : start + 3] or selected_facts[:2]
        ids = []
        for fact in group:
            for eid in fact.get("evidence_ids", []):
                if eid and eid not in ids:
                    ids.append(eid)
        ids = ids[:4]
        key_points = []
        for fact in group:
            statement = fact.get("statement", "")[:80]
            if statement and statement not in key_points:
                key_points.append(statement)
        key_points = key_points[:3]
        if not key_points:
            key_points = [f"补充证据：{gap}" for gap in coverage.get("gaps", [])[:2]]
        outline_sections.append(
            {
                "heading": heading,
                "purpose": purpose,
                "key_points": key_points,
                "evidence_ids": ids,
                "word_target": targets,
            }
        )
    return {
        "id": "O1",
        "project_id": context["project"]["id"],
        "topic_id": topic["id"],
        "title": topic["title"],
        "sections": outline_sections,
        "open_questions": coverage.get("gaps", [])[:5],
        "status": "proposed",
    }


def _model_outline(context: Dict[str, Any], topic: Dict[str, Any], sections: int) -> Optional[Dict[str, Any]]:
    if not models.available():
        return None
    system = (
        "你是 Folovo 的大纲编辑。只使用给定证据，输出 JSON："
        "{\"sections\":[{\"heading\",\"purpose\",\"key_points\",\"evidence_ids\",\"word_target\"}],\"open_questions\":[]}。"
        "必须有反方/未知一节；每节至少 1 个 evidence_id。" + BUSINESS_RULES
    )
    user = json.dumps({"topic": topic, "facts": context["facts"][:50], "coverage": context["coverage"], "sections": sections}, ensure_ascii=False)
    data = models.call_json(system, user)
    sections_data = (data or {}).get("sections")
    if not isinstance(sections_data, list) or len(sections_data) < 3:
        return None
    return {
        "id": "O1",
        "project_id": context["project"]["id"],
        "topic_id": topic["id"],
        "title": topic["title"],
        "sections": sections_data[:7],
        "open_questions": (data or {}).get("open_questions") or [],
        "status": "proposed",
    }


def generate_outline(project_id: str, topic_id: Optional[str] = None, sections: int = 5, use_model: bool = True) -> Dict[str, Any]:
    context = load_context(project_id)
    topic_id = topic_id or context["project"].get("selected_topic_id")
    topic = next((item for item in context["topics"] if item.get("id") == topic_id), None)
    if not topic:
        raise ValueError("请先选择选题：folovo select-topic <project> <topic_id>")
    projects.require_current_dependency(context["project"], topic, "选题")
    outline = _model_outline(context, topic, sections) if use_model else None
    if not outline:
        outline = _fallback_outline(context, topic, sections)
    project = context["project"]
    _stamp(project, outline)
    write_json(project_id, f"outlines/{outline['id']}.json", outline)
    project["status"] = "outline_ready"
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_outlines (project_id, outline_id, topic_id, status, data) VALUES (?, ?, ?, ?, ?)",
            (project_id, outline["id"], topic["id"], outline.get("status", ""), json.dumps(outline, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.outline.generated", task_id=projects.content_task_id(project_id),
                    details={"phase": "outline", "page_count": len(outline.get("sections") or []),
                             "stage_id": "outline"})
    return outline


def confirm_outline(project_id: str, outline_id: str = "O1") -> Dict[str, Any]:
    outline = read_json(project_id, f"outlines/{outline_id}.json")
    if not outline:
        raise FileNotFoundError(f"outline not found: {outline_id}")
    projects.require_current_dependency(load_project(project_id), outline, "大纲")
    outline["status"] = "confirmed"
    write_json(project_id, f"outlines/{outline_id}.json", outline)
    project = load_project(project_id)
    project["status"] = "outline_confirmed"
    save_project(project)
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.outline.confirmed", task_id=projects.content_task_id(project_id),
                    details={"phase": "outline", "stage_id": "outline_confirmation"})
    return outline


def _sentence_ledger(markdown: str) -> List[Dict[str, Any]]:
    ledger = []
    for index, sentence in enumerate(re.split(r"(?<=[。！？!?])", markdown), start=1):
        sentence = sentence.strip()
        ids = re.findall(r"\[E(\d+)\]", sentence)
        if sentence and ids:
            ledger.append({"sentence_id": f"s{index}", "claim": sentence[:240], "evidence_ids": [f"E{eid}" for eid in ids], "status": "supported"})
    return ledger


def _fallback_draft(context: Dict[str, Any], outline: Dict[str, Any], topic: Dict[str, Any]) -> Dict[str, Any]:
    facts = context["facts"]
    evidence_map = _evidence_map(context["items"], facts)
    facts_by_evidence = {}
    for fact in facts:
        for eid in fact.get("evidence_ids", []):
            facts_by_evidence.setdefault(eid, fact)
    title = topic.get("title") or outline.get("title") or "未命名"
    lines = [f"# {title}", ""]
    lines.append(f"> 证据基础：{len(context['items'])} 条材料，{len(facts)} 条可引用事实。当前为离线骨架稿；数字、引语请打开原文核对，接入模型后可生成完整长稿。")
    lines.append("")
    lines.append("这篇文章不急着先下结论。先把事实、约束和反方证据摆开，再看哪些判断站得住。")
    lines.append("")
    transitions = [
        "这也是为什么现在值得写：材料已经足够形成判断，但还缺一个把事实串起来的框架。",
        "事实本身并不复杂，复杂的是它们出现的时间顺序，以及彼此矛盾的地方。",
        "机制层的关键不是谁对谁错，而是约束条件如何改变了参与方的选择。",
        "对读者来说，真正有用的不是站队，而是知道哪些结论有证据、哪些还需要观察。",
        "在证据边界内，可以带走的判断是：先看约束，再看结论。",
    ]
    for index, section in enumerate(outline.get("sections", [])):
        lines.append(f"## {section.get('heading', '')}")
        lines.append("")
        group = [facts_by_evidence[eid] for eid in section.get("evidence_ids", []) if eid in facts_by_evidence]
        if not group:
            gaps = section.get("key_points") or context["coverage"].get("gaps") or ["证据不足，暂不展开"]
            lines.append("> 这一节证据不足：" + "；".join(str(gap) for gap in gaps[:2]))
            lines.append("")
            continue
        for fact in group[:3]:
            ids = "".join(f"[{eid}]" for eid in fact.get("evidence_ids", []))
            lines.append(f"{fact.get('statement', '').rstrip('。')}。{ids}")
            lines.append("")
        lines.append(transitions[min(index, len(transitions) - 1)])
        lines.append("")
    lines.append("## 参考来源")
    lines.append("")
    for eid, row in sorted(evidence_map.items(), key=lambda pair: int(pair[0][1:])):
        title_text = row.get("title") or row.get("statement") or eid
        url = row.get("url") or ""
        lines.append(f"- {eid} {title_text}" + (f"：{url}" if url else ""))
    markdown = "\n".join(lines).strip() + "\n"
    return {
        "id": "D1",
        "project_id": context["project"]["id"],
        "outline_id": outline["id"],
        "platform": context["project"].get("primary_platform") or "wechat",
        "canonical": True,
        "markdown": markdown,
        "citations": {eid: row.get("url", "") for eid, row in evidence_map.items()},
        "claim_ledger": _sentence_ledger(markdown),
        "word_count": len(re.sub(r"\s", "", markdown)),
        "mode": "skeleton",
        "status": "draft_ready",
    }


def _writing_engine(system: str) -> tuple:
    record = knowledge.load_voice_module("writing_engine")
    if not record.get("available"):
        return system, {"name": "writing_engine", "available": False,
                        "reason": str(record.get("reason") or "module unavailable")}
    identity = knowledge.voice_identity(record)
    directives = str(record.get("text") or "").strip()
    if directives:
        system += "\n\nApply the loaded My Voice Writing Engine instructions:\n" + directives
    return system, identity


def _model_draft(context: Dict[str, Any], outline: Dict[str, Any], topic: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not models.available():
        return None
    system = (
        "你是 Folovo 的成稿编辑。只使用给定证据，逐节写；每个事实句必须带 [E01] 形式的引用。"
        "返回 JSON：{\"markdown\":\"...\",\"claim_ledger\":[{\"sentence_id\",\"claim\",\"evidence_ids\",\"status\"}]}。"
        "不要写证据里没有的数字、引语或公司。" + BUSINESS_RULES
    )
    system, writing_engine = _writing_engine(system)
    user = json.dumps({"topic": topic, "outline": outline, "facts": context["facts"][:60], "coverage": context["coverage"]}, ensure_ascii=False)
    data = models.call_json(system, user)
    if not data or not data.get("markdown"):
        return None
    markdown = str(data["markdown"]).strip() + "\n"
    return {
        "id": "D1",
        "project_id": context["project"]["id"],
        "outline_id": outline["id"],
        "platform": context["project"].get("primary_platform") or "wechat",
        "canonical": True,
        "markdown": markdown,
        "citations": {},
        "claim_ledger": data.get("claim_ledger") or _sentence_ledger(markdown),
        "word_count": len(re.sub(r"\s", "", markdown)),
        "mode": "model",
        "writing_engine": writing_engine,
        "status": "draft_ready",
    }


def _model_platform(context: Dict[str, Any], markdown: str, platform: str) -> tuple:
    if not models.available():
        return None, None
    profile = load_profiles().get(platform) or {}
    system = (
        "You are Folovo's platform editor. Adapt the canonical article to the target platform profile. "
        "Never change facts, numbers, quotes or key counterevidence. "
        "Return JSON: {\"markdown\": \"...\"}." + BUSINESS_RULES
    )
    system, writing_engine = _writing_engine(system)
    user = json.dumps(
        {
            "platform": profile,
            "canonical": markdown,
            "entities": context.get("entities", []),
            "evidence": _evidence_map(context["items"], context["facts"]),
        },
        ensure_ascii=False,
    )
    data = models.call_json(system, user)
    return (str((data or {}).get("markdown") or "").strip() or None), writing_engine


def generate_draft(project_id: str, outline_id: str = "O1", platforms: Optional[List[str]] = None, use_model: bool = True) -> Dict[str, Any]:
    context = load_context(project_id)
    project = context["project"]
    if project.get("intent") == "polish":
        outline = read_json(project_id, f"outlines/{outline_id}.json") or {"id": outline_id, "sections": []}
        topic = {}
        draft = _model_draft(context, outline, topic) if use_model else None
        if not draft:
            seed = project.get("seed") or {}
            article = seed.get("article") or {}
            markdown = article.get("text") or seed.get("text") or ""
            if not markdown.strip():
                raise ValueError("direct polish requires the user's original text")
            draft = {
                "id": "D1",
                "project_id": project_id,
                "outline_id": outline_id,
                "platform": project.get("primary_platform") or "wechat",
                "canonical": True,
                "markdown": markdown,
                "citations": {},
                "claim_ledger": _sentence_ledger(markdown),
                "word_count": len(re.sub(r"\s", "", markdown)),
                "mode": "polish",
                "status": "draft_ready",
            }
    else:
        outline = read_json(project_id, f"outlines/{outline_id}.json")
        if not outline:
            raise FileNotFoundError(f"outline not found: {outline_id}")
        projects.require_current_dependency(project, outline, "大纲")
        if outline.get("status") != "confirmed":
            raise ValueError("大纲尚未确认：folovo confirm-outline <project> <outline_id>")
        topic = next((item for item in context["topics"] if item.get("id") == outline.get("topic_id")), None) or {}
        draft = _model_draft(context, outline, topic) if use_model else None
        if not draft:
            draft = _fallback_draft(context, outline, topic)
    project = context["project"]
    _stamp(project, draft)
    selected = platforms or project.get("platforms") or [project.get("primary_platform") or "wechat"]
    evidence_map = _evidence_map(context["items"], context["facts"])
    tags = [entity.get("name", "") for entity in context["entities"][:6]]
    tags.extend(["AI", "科技", "产品", "行业"])
    variants = []
    for platform in selected:
        platform = platform.strip().lower()
        if platform not in load_profiles():
            continue
        variant_md, writing_engine = _model_platform(
            context, draft["markdown"], platform) if use_model else (None, None)
        model_variant = variant_md
        if not variant_md:
            variant_md = adapt_fallback(draft["markdown"], platform, evidence_map, tags)
        variant_id = f"{draft['id']}-{platform}"
        variant = {
            "id": variant_id,
            "platform": platform,
            "markdown": variant_md,
            "fit": fit(variant_md, platform),
            "status": "generated",
        }
        if model_variant and writing_engine is not None:
            variant["writing_engine"] = writing_engine
        _stamp(project, variant)
        variants.append(variant)
        write_json(project_id, f"drafts/{variant_id}.json", variant)
        (projects.project_dir(project_id) / "drafts" / f"{variant_id}.md").write_text(variant_md, encoding="utf-8")
    draft["variants"] = [{"platform": variant["platform"], "draft_id": variant["id"], "status": "generated"} for variant in variants]
    write_json(project_id, f"drafts/{draft['id']}.json", draft)
    (projects.project_dir(project_id) / "drafts" / f"{draft['id']}.md").write_text(draft["markdown"], encoding="utf-8")
    write_json(project_id, "platforms.json", {"selected": selected, "variants": {variant["platform"]: variant["id"] for variant in variants}})
    project["status"] = "draft_ready"
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_drafts (project_id, draft_id, outline_id, platform, status, data) VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, draft["id"], outline_id, draft.get("platform", ""), draft.get("status", ""), json.dumps(draft, ensure_ascii=False)),
        )
        for variant in variants:
            conn.execute(
                "INSERT OR REPLACE INTO content_platform_variants (project_id, draft_id, platform, variant_id, status, data) VALUES (?, ?, ?, ?, ?, ?)",
                (project_id, draft["id"], variant["platform"], variant["id"], variant["status"], json.dumps(variant, ensure_ascii=False)),
            )
        conn.commit()
    finally:
        conn.close()
    words = len(str(draft.get("markdown") or "").split())
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.draft.generated", task_id=projects.content_task_id(project_id),
                    details={"phase": "draft", "record_count": words,
                             "record_count_bucket": (
                                 "0" if words <= 0 else "1-9" if words < 10 else
                                 "10-99" if words < 100 else "100-999" if words < 1000 else "1000+"),
                             "stage_id": "draft"})
    return {"draft": draft, "variants": variants}


def prompt_pack(project_id: str, stage: str, platform: Optional[str] = None) -> Dict[str, Any]:
    context = load_context(project_id)
    topic = next((item for item in context["topics"] if item.get("id") == context["project"].get("selected_topic_id")), None) or {}
    outline = read_json(project_id, "outlines/O1.json", {})
    writing_engine = None
    if stage == "seed_analyze":
        system = "Extract entities, claims, questions and search queries from the seed. Return JSON."
        user = json.dumps({"seed": context["project"].get("seed"), "type": context["project"].get("seed_type")}, ensure_ascii=False)
        schema = {"entities": [], "claims": [], "questions": [], "queries": []}
    elif stage == "topics":
        system = "Create 3-5 evidence-grounded content topics. Return JSON {topics:[...]}."
        user = json.dumps({"facts": context["facts"], "entities": context["entities"], "coverage": context["coverage"]}, ensure_ascii=False)
        schema = {"topics": [{"title": "", "thesis": "", "angle": "", "why_now": "", "evidence_ids": [], "gaps": [], "risk": [], "score": 0}]}
    elif stage == "outline":
        system = "Create a 4-7 section outline from the selected topic and evidence. Return JSON {sections:[...],open_questions:[]}."
        user = json.dumps({"topic": topic, "facts": context["facts"], "coverage": context["coverage"]}, ensure_ascii=False)
        schema = {"sections": [{"heading": "", "purpose": "", "key_points": [], "evidence_ids": [], "word_target": 0}], "open_questions": []}
    elif stage == "draft":
        system = "Write the article section by section from the outline and evidence. Every factual sentence needs [E01]. Return JSON {markdown,claim_ledger}."
        user = json.dumps({"topic": topic, "outline": outline, "facts": context["facts"]}, ensure_ascii=False)
        schema = {"markdown": "", "claim_ledger": [{"sentence_id": "", "claim": "", "evidence_ids": [], "status": "supported"}]}
    elif stage == "platform_adapt":
        platform_id = platform or context["project"].get("primary_platform") or "wechat"
        canonical = read_json(project_id, "drafts/D1.json", {}).get("markdown", "")
        system = "Adapt the canonical article to the platform profile. Never change facts, numbers, quotes or counterevidence. Return JSON {markdown}."
        user = json.dumps({"platform": load_profiles().get(platform_id, {}), "canonical": canonical, "entities": context["entities"]}, ensure_ascii=False)
        schema = {"markdown": ""}
    else:
        raise ValueError(f"unknown stage: {stage}")
    if stage != "seed_analyze" and BUSINESS_RULES not in system:
        system = system + " " + BUSINESS_RULES
    if stage in ("draft", "platform_adapt"):
        system, writing_engine = _writing_engine(system)
    user_data = json.loads(user)
    product = context["project"].get("product") or {}
    user_data["product"] = product
    user = json.dumps(user_data, ensure_ascii=False)
    pack = {"project_id": project_id, "stage": stage, "system": system, "user": user,
            "schema": schema, "product": product,
            "host_context_revision": int(context["project"].get("host_context_revision") or 0)}
    if writing_engine is not None:
        pack["writing_engine"] = writing_engine
    if stage in ("draft", "platform_adapt"):
        prompt_sha256 = "sha256:" + hashlib.sha256(json.dumps(
            pack, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        pack["prompt_sha256"] = prompt_sha256
        project = context["project"]
        issued = dict(project.get("issued_prompts") or {})
        issued[prompt_sha256] = {
            "stage": stage,
            "platform": (platform_id if stage == "platform_adapt" else ""),
            "host_context_revision": pack["host_context_revision"],
            "writing_engine": writing_engine,
        }
        project["issued_prompts"] = issued
        save_project(project)
    return pack


def _apply_response(project_id: str, stage: str, response: Dict[str, Any],
                    writing_engine: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if stage == "seed_analyze":
        project = load_project(project_id)
        project.setdefault("seed", {})["entities"] = response.get("entities") or project.get("seed", {}).get("entities", [])
        write_json(project_id, "seed_analysis.json", response)
        save_project(project)
        return response
    if stage == "topics":
        gate_info = research.gate(project_id)
        if gate_info["blocked"]:
            raise ValueError(
                "证据不足，不能写入选题："
                + "；".join(gate_info["blockers"])
                + f"。先补证据，或运行 folovo accept-gap {project_id} --note '<原因>'"
            )
        topics = response.get("topics") or []
        if len(topics) < 3:
            raise ValueError("topics response needs at least 3 topics")
        normalized = []
        project = load_project(project_id)
        for index, topic in enumerate(topics, start=1):
            topic = dict(topic)
            topic["id"] = f"T{index}"
            topic["project_id"] = project_id
            topic["status"] = topic.get("status", "proposed")
            _stamp(project, topic)
            normalized.append(topic)
        write_json(project_id, "topics.json", normalized)
        project["status"] = "topics_ready"
        save_project(project)
        return {"topics": normalized}
    if stage == "outline":
        outline = dict(response)
        outline.setdefault("id", "O1")
        outline["project_id"] = project_id
        outline.setdefault("status", "proposed")
        project = load_project(project_id)
        _stamp(project, outline)
        write_json(project_id, f"outlines/{outline['id']}.json", outline)
        project["status"] = "outline_ready"
        save_project(project)
        return outline
    if stage == "draft":
        if not str(response.get("markdown") or "").strip():
            raise ValueError("draft response needs non-empty markdown")
        context = load_context(project_id)
        outline = read_json(project_id, "outlines/O1.json", {})
        draft = {
            "id": "D1",
            "project_id": project_id,
            "outline_id": outline.get("id", "O1"),
            "platform": context["project"].get("primary_platform") or "wechat",
            "canonical": True,
            "markdown": response.get("markdown", ""),
            "citations": {},
            "claim_ledger": response.get("claim_ledger") or _sentence_ledger(response.get("markdown", "")),
            "word_count": len(re.sub(r"\s", "", response.get("markdown", ""))),
            "mode": "model",
            "status": "draft_ready",
        }
        if writing_engine is not None:
            draft["writing_engine"] = writing_engine
            draft["writing_prompt_sha256"] = response["prompt_sha256"]
        _stamp(context["project"], draft)
        write_json(project_id, f"drafts/{draft['id']}.json", draft)
        (projects.project_dir(project_id) / "drafts" / f"{draft['id']}.md").write_text(draft["markdown"], encoding="utf-8")
        platforms_list = context["project"].get("platforms") or [context["project"].get("primary_platform") or "wechat"]
        evidence_map = _evidence_map(context["items"], context["facts"])
        tags = [entity.get("name", "") for entity in context["entities"][:6]] + ["AI", "科技", "产品", "行业"]
        variants = []
        for platform in platforms_list:
            platform = str(platform).strip().lower()
            if platform not in load_profiles():
                continue
            variant_md = adapt_fallback(draft["markdown"], platform, evidence_map, tags)
            variant = {
                "id": f"{draft['id']}-{platform}",
                "platform": platform,
                "markdown": variant_md,
                "fit": fit(variant_md, platform),
                "status": "generated",
            }
            _stamp(context["project"], variant)
            variants.append(variant)
            write_json(project_id, f"drafts/{variant['id']}.json", variant)
            (projects.project_dir(project_id) / "drafts" / f"{variant['id']}.md").write_text(variant_md, encoding="utf-8")
        draft["variants"] = [{"platform": v["platform"], "draft_id": v["id"], "status": "generated"} for v in variants]
        write_json(project_id, f"drafts/{draft['id']}.json", draft)
        write_json(project_id, "platforms.json", {"selected": platforms_list, "variants": {v["platform"]: v["id"] for v in variants}})
        project = load_project(project_id)
        project["status"] = "draft_ready"
        plan = routing.for_project(project)
        completed = {
            "research": bool(context["items"]),
            "topics": bool(context["topics"]),
            "outline": bool(outline),
        }
        skipped = [name for name in ("research", "topics", "outline")
                   if name in (plan.get("optional_stages") or []) and not completed[name]]
        project["open_path"] = {
            "mode": "host_direct", "skipped_stages": skipped,
            "recorded_at": iso(now_utc()),
            "boundary": "只跳过当前意图声明为可选且没有已有产出的阶段；质量门与人工批准不变",
        }
        save_project(project)
        return draft
    if stage == "platform_adapt":
        platform_id = response.get("platform") or load_project(project_id).get("primary_platform") or "wechat"
        markdown = str(response.get("markdown") or "").strip()
        if not markdown:
            raise ValueError("platform_adapt response needs markdown")
        variant = {"id": f"D1-{platform_id}", "platform": platform_id, "markdown": markdown + "\n",
                   "fit": fit(markdown, platform_id), "status": "generated"}
        if writing_engine is not None:
            variant["writing_engine"] = writing_engine
            variant["writing_prompt_sha256"] = response["prompt_sha256"]
        _stamp(load_project(project_id), variant)
        write_json(project_id, f"drafts/D1-{platform_id}.json", variant)
        (projects.project_dir(project_id) / "drafts" / f"D1-{platform_id}.md").write_text(variant["markdown"], encoding="utf-8")
        return variant
    raise ValueError(f"unknown stage: {stage}")


def _response_writing_engine(project: Dict[str, Any], stage: str,
                             response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if stage not in ("draft", "platform_adapt"):
        return None
    prompt_sha256 = str(response.get("prompt_sha256") or "")
    claimed = response.get("writing_engine")
    if not prompt_sha256 and claimed is None:
        return None
    issued = (project.get("issued_prompts") or {}).get(prompt_sha256)
    if not isinstance(issued, dict):
        raise ValueError("host response Writing Engine identity has no verified issued prompt binding")
    if issued.get("stage") != stage:
        raise ValueError("host response prompt stage does not match the issued prompt")
    current_revision = int(project.get("host_context_revision") or 0)
    if int(issued.get("host_context_revision") or 0) != current_revision:
        raise ValueError("host response prompt identity belongs to a stale context revision")
    if stage == "platform_adapt":
        platform_id = response.get("platform") or project.get("primary_platform") or "wechat"
        if issued.get("platform") != platform_id:
            raise ValueError("host response prompt platform does not match the issued prompt")
    expected = issued.get("writing_engine")
    if claimed != expected:
        raise ValueError("host response writing_engine does not match the issued prompt")
    if not expected or expected.get("available") is False:
        return None
    return expected


def apply_response(project_id: str, stage: str, response: Dict[str, Any],
                   *, provenance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Apply a host-generated result and record who produced it.

    The result still goes through the same stage validation and quality gates;
    provenance is an audit record, not an acceptance claim.
    """
    project = load_project(project_id)
    current_revision = int(project.get("host_context_revision") or 0)
    supplied_revision = response.get("host_context_revision", 0)
    try:
        supplied_revision = int(supplied_revision)
    except (TypeError, ValueError):
        raise ValueError("host response host_context_revision must be an integer")
    if supplied_revision != current_revision:
        raise ValueError(
            "host response revision=%s is stale; current host_context_revision=%s" %
            (supplied_revision, current_revision))
    if stage == "outline":
        topic_id = response.get("topic_id") or project.get("selected_topic_id")
        topic = next((item for item in read_json(project_id, "topics.json", [])
                      if item.get("id") == topic_id), None)
        if topic:
            projects.require_current_dependency(project, topic, "选题")
    elif stage == "draft":
        outline = read_json(project_id, "outlines/O1.json", {})
        if outline:
            projects.require_current_dependency(project, outline, "大纲")
    elif stage == "platform_adapt":
        canonical = read_json(project_id, "drafts/D1.json", {})
        if canonical:
            projects.require_current_dependency(project, canonical, "草稿")
    writing_engine = _response_writing_engine(project, stage, response)
    prepared = dict(response)
    _stamp(project, prepared)
    result = _apply_response(project_id, stage, prepared, writing_engine=writing_engine)
    if provenance:
        project = load_project(project_id)
        digest = "sha256:" + hashlib.sha256(
            json.dumps(response, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        project.setdefault("host_submissions", []).append({
            "stage": stage,
            "at": iso(now_utc()),
            "host": str(provenance.get("host") or ""),
            "model": str(provenance.get("model") or ""),
            "session": str(provenance.get("session") or ""),
            "payload_sha256": digest,
        })
        save_project(project)
    return result
