from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import projects, routing, store
from .dedup import cluster_items, dedupe
from .ingest import fetch_article, seed_entities, seed_queries
from . import telemetry as _telemetry
from .normalize import canonical_url, clean_text, iso, now_utc, parse_datetime
from .projects import (
    append_jsonl,
    load_project,
    read_json,
    read_jsonl,
    save_project,
    set_status,
    write_json,
    write_jsonl,
)
from .rank import rank_items
from .schema import make_source
from .sources import fetch_all, resolve_sources

SEED_SOURCE = make_source("seed", "用户输入", "seed", "zh", 1.2)
WEB_SOURCE = make_source("web", "网页", "web_article", "mixed", 1.0)
CLAIM_WORDS = (
    "发布", "推出", "宣布", "收购", "融资", "增长", "下降", "超过", "达到",
    "支持", "不支持", "问题", "风险", "裁员", "召回", "判决", "处罚", "合作",
    "定价", "售价", "上线", "开源", "测试", "评测", "对比", "认为", "表示",
)


def _seed_item(project: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    seed = project.get("seed") or {}
    article = seed.get("article") or {}
    if article.get("text") or article.get("title"):
        text = article.get("text") or ""
        return {
            "id": f"seed-{project['id']}",
            "source": dict(SEED_SOURCE),
            "title": clean_text(article.get("title") or project.get("title"), 300),
            "title_original": None,
            "summary": clean_text(article.get("summary") or text[:600], 900),
            "content_excerpt": clean_text(text, 1500),
            "url": canonical_url(article.get("url") or ""),
            "url_page": article.get("url") or f"local://{project['id']}/seed",
            "author": article.get("author"),
            "published_at": article.get("published_at"),
            "fetched_at": iso(now_utc()),
            "lang": "zh",
            "category": "other",
            "tags": ["seed"],
            "native": {"score": None, "score_kind": "seed", "content_hash": article.get("content_hash")},
            "query": {},
            "rank_score": 100.0,
            "cluster_id": "",
            "duplicate_of": None,
            "also_seen_in": [],
            "duplicate_count": 1,
            "published_at_estimated": not bool(article.get("published_at")),
        }
    text = clean_text(seed.get("text") or "", 3000)
    if not text:
        return None
    return {
        "id": f"seed-{project['id']}",
        "source": dict(SEED_SOURCE),
        "title": clean_text(project.get("title") or text, 300),
        "title_original": None,
        "summary": text[:900],
        "content_excerpt": clean_text(text, 1500),
        "url": "",
        "url_page": f"local://{project['id']}/seed",
        "author": None,
        "published_at": None,
        "fetched_at": iso(now_utc()),
        "lang": "zh",
        "category": "other",
        "tags": ["seed"],
        "native": {"score": None, "score_kind": "seed"},
        "query": {},
        "rank_score": 100.0,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
        "published_at_estimated": True,
    }


def _web_item(article: Dict[str, Any], kind: str = "web_article") -> Optional[Dict[str, Any]]:
    text = article.get("text") or ""
    if not text and not article.get("title"):
        return None
    blob = ((article.get("title") or "") + " " + text).lower()
    if any(marker in blob for marker in ("cf_app_waf", "cf-browser-verification", "just a moment", "access denied", "enable javascript")):
        return None
    digest = article.get("content_hash") or hashlib.sha1(((article.get("url") or "") + (article.get("title") or "")).encode("utf-8")).hexdigest()
    source = dict(WEB_SOURCE)
    if kind in ("official", "media", "community"):
        source["kind"] = kind
        source["name"] = {"official": "官方", "media": "媒体", "community": "社区"}[kind]
        source["weight"] = 1.1 if kind == "official" else 1.0
    return {
        "id": "web-" + re.sub(r"[^a-zA-Z0-9]", "", digest)[:12],
        "source": source,
        "title": clean_text(article.get("title"), 300),
        "title_original": None,
        "summary": clean_text(article.get("summary") or text[:600], 900),
        "content_excerpt": clean_text(text, 1500),
        "url": canonical_url(article.get("url") or ""),
        "url_page": article.get("url") or "",
        "author": article.get("author"),
        "published_at": article.get("published_at"),
        "fetched_at": article.get("fetched_at") or iso(now_utc()),
        "lang": "zh",
        "category": "other",
        "tags": ["web"],
        "native": {"score": None, "score_kind": "web", "content_hash": article.get("content_hash")},
        "query": {},
        "rank_score": 90.0,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
        "published_at_estimated": not bool(article.get("published_at")),
    }


def plan_queries(project: Dict[str, Any]) -> List[str]:
    seed = project.get("seed") or {}
    text = seed.get("text") or project.get("title") or ""
    if project.get("seed_type") == "article":
        text = project.get("title") or text[:120]
    entities = seed.get("entities") or seed_entities(text)
    if not entities:
        entities = seed_entities(text + " " + (seed.get("article") or {}).get("text", ""))
    return seed_queries(text, project.get("seed_type", "unknown"), entities)


def _assign_evidence(items: List[Dict[str, Any]]) -> None:
    used = []
    for item in items:
        eid = item.get("evidence_id")
        if eid and eid.startswith("E") and eid[1:].isdigit():
            used.append(int(eid[1:]))
    next_index = max(used, default=0) + 1
    for item in items:
        if not item.get("evidence_id"):
            item["evidence_id"] = f"E{next_index:02d}"
            next_index += 1


def _save_sources(project_id: str, items: List[Dict[str, Any]]) -> None:
    rows = []
    seen = set()
    for item in items:
        source = item.get("source") or {}
        source_id = source.get("id", "")
        if source_id in seen:
            continue
        seen.add(source_id)
        rows.append(
            {
                "source_id": source_id,
                "type": source.get("kind", ""),
                "url": item.get("url") or item.get("url_page"),
                "title": source.get("name", ""),
                "trust_tier": "T1" if source.get("kind") in ("official", "seed") else "T2",
                "status": "fetched",
            }
        )
    write_jsonl(project_id, "sources.jsonl", rows)


def _db_save_research(project_id: str, items: List[Dict[str, Any]], facts: List[Dict[str, Any]], entities: List[Dict[str, Any]]) -> None:
    conn = store.connect(None)
    try:
        for item in items:
            source = item.get("source") or {}
            conn.execute(
                "INSERT OR REPLACE INTO content_items "
                "(project_id, item_id, evidence_id, source_id, title, url, published_at, lang, category, rank_score, data) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id, item.get("id", ""), item.get("evidence_id", ""), source.get("id", ""),
                    item.get("title", ""), item.get("url", ""), item.get("published_at", ""),
                    item.get("lang", ""), item.get("category", ""), item.get("rank_score", 0),
                    json.dumps(item, ensure_ascii=False),
                ),
            )
        for fact in facts:
            conn.execute(
                "INSERT OR REPLACE INTO content_facts (project_id, fact_id, statement, evidence_ids, status, data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project_id, fact["fact_id"], fact["statement"],
                    json.dumps(fact.get("evidence_ids", []), ensure_ascii=False),
                    fact.get("status", ""), json.dumps(fact, ensure_ascii=False),
                ),
            )
        for entity in entities:
            conn.execute(
                "INSERT OR REPLACE INTO content_entities (project_id, entity_id, name, type, aliases, data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project_id, entity["entity_id"], entity["name"], entity.get("type", ""),
                    json.dumps(entity.get("aliases", []), ensure_ascii=False),
                    json.dumps(entity, ensure_ascii=False),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _facts_from_items(items: List[Dict[str, Any]], entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    entity_names = [entity["name"] for entity in entities]
    facts: List[Dict[str, Any]] = []
    for item in items:
        eid = item.get("evidence_id", "")
        text = (item.get("summary") or "") + "。" + (item.get("title") or "")
        sentences = [s.strip() for s in re.split(r"[。！？!?]", text) if 15 <= len(s.strip()) <= 220]
        added = 0
        for sentence in sentences:
            has_signal = bool(re.search(r"\d", sentence)) or any(word in sentence for word in CLAIM_WORDS) or any(name in sentence for name in entity_names)
            if not has_signal:
                continue
            fact_id = f"F{len(facts) + 1:03d}"
            facts.append(
                {
                    "fact_id": fact_id,
                    "statement": clean_text(sentence, 240),
                    "evidence_ids": [eid],
                    "source_id": (item.get("source") or {}).get("id", ""),
                    "source_url": item.get("url") or item.get("url_page"),
                    "source_title": item.get("title"),
                    "status": "supported",
                    "confidence": 0.7,
                    "quote": clean_text(sentence, 240),
                }
            )
            added += 1
            if added >= 2:
                break
    return facts


def _entities_from_items(project: Dict[str, Any], items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seed = project.get("seed") or {}
    names: List[str] = list(seed.get("entities") or [])
    for item in items:
        names.extend(seed_entities((item.get("title") or "") + " " + (item.get("summary") or ""), limit=4))
    seen = set()
    entities: List[Dict[str, Any]] = []
    for name in names:
        name = clean_text(name, 60)
        if not name or name in seen:
            continue
        seen.add(name)
        lower = name.lower()
        if any(word in name for word in ("公司", "集团", "科技", "实验室", "研究院")):
            kind = "company"
        elif any(word in name for word in ("产品", "平台", "模型", "机器人", "设备")):
            kind = "product"
        elif any(word in name for word in ("创始人", "CEO", "教授", "博士")):
            kind = "person"
        else:
            kind = "technology"
        entities.append({"entity_id": f"ENT{len(entities)+1:02d}", "name": name, "type": kind, "aliases": []})
    return entities[:20]


def coverage(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    items = read_jsonl(project_id, "items.jsonl")
    facts = read_jsonl(project_id, "facts.jsonl")
    by_source: Dict[str, int] = {}
    by_category: Dict[str, int] = {}
    domains = set()
    official = 0
    seed_sources = 0
    for item in items:
        source = item.get("source") or {}
        source_id = source.get("id", "unknown")
        by_source[source_id] = by_source.get(source_id, 0) + 1
        by_category[item.get("category", "other")] = by_category.get(item.get("category", "other"), 0) + 1
        url = item.get("url") or ""
        if "://" in url:
            domains.add(url.split("://", 1)[1].split("/", 1)[0].lower())
        if source.get("kind") == "official":
            official += 1
        if source.get("kind") == "seed":
            seed_sources += 1
    independent = len(cluster_items(items))
    gaps: List[str] = []
    if len(items) < 8:
        gaps.append(f"证据只有 {len(items)} 条，少于 8 条")
    if independent < 2:
        gaps.append("独立来源不足，至少需要 2 个（同一报道的转载已合并）")
    if official == 0:
        gaps.append("缺少官方/一手来源")
    if not facts:
        gaps.append("尚未抽出可引用的事实")
    return {
        "project_id": project_id,
        "seed_type": project.get("seed_type"),
        "items": len(items),
        "facts": len(facts),
        "independent_sources": independent,
        "distinct_domains": len(domains),
        "official_sources": official,
        "seed_sources": seed_sources,
        "by_source": by_source,
        "by_category": by_category,
        "gaps": gaps,
        "verdict": "PASS" if not gaps else "PASS_WITH_GAP",
    }


GATE_MIN_EXTERNAL_ITEMS = 4
GATE_MIN_INDEPENDENT_SOURCES = 3
OFFICIAL_REQUIRED_TYPES = ("company", "product", "event")


def _evidence_fingerprint(project_id: str, blockers: List[str]) -> str:
    """Bind a gap acceptance to the current gap list and the evidence snapshot."""
    digest = hashlib.sha256()
    digest.update("\n".join(sorted(blockers)).encode("utf-8"))
    for name in ("items.jsonl", "facts.jsonl"):
        for row in read_jsonl(project_id, name):
            identity = str(
                row.get("content_hash")
                or row.get("url")
                or row.get("quote")
                or row.get("statement")
                or ""
            )
            key = str(row.get("evidence_id") or row.get("fact_id") or row.get("id") or "")
            digest.update(("|" + key + identity).encode("utf-8"))
    return "sha256:" + digest.hexdigest()


def gate(project_id: str) -> Dict[str, Any]:
    """Evidence sufficiency gate before topic generation.

    External evidence excludes the user's own seed. A project may continue when
    the minimums are met, or when the user has explicitly accepted the gaps.
    """
    project = load_project(project_id)
    cov = read_json(project_id, "coverage.json", {}) or {}
    if not cov:
        cov = coverage(project_id)
    external_items = max(0, int(cov.get("items", 0)) - int(cov.get("seed_sources", 0)))
    independent = int(cov.get("independent_sources", 0))
    official = int(cov.get("official_sources", 0))
    # 下限按生产意图取：润色/热点不该被深度文章的门槛卡死，报告该更严。
    limits = routing.thresholds(project)
    blockers: List[str] = []
    if external_items < limits["min_external_items"]:
        blockers.append(
            f"外部证据只有 {external_items} 条，至少需要 {limits['min_external_items']} 条（不含用户输入）")
    if independent < limits["min_independent_sources"]:
        blockers.append(
            f"独立来源只有 {independent} 个，至少需要 {limits['min_independent_sources']} 个")
    if limits["official_required"] and official == 0:
        blockers.append("缺少官方/一手来源（公司/产品/事件类题材需要）")
    accepted = project.get("accepted_gaps") or {}
    accepted_valid = False
    stale_reason = ""
    if accepted:
        stored_gaps = sorted(str(item) for item in (accepted.get("gaps") or []))
        fingerprint = _evidence_fingerprint(project_id, blockers)
        if stored_gaps != sorted(blockers):
            stale_reason = "缺口已变化：接受时记录的缺口与当前不一致，需要重新确认"
        elif accepted.get("fingerprint") and accepted["fingerprint"] != fingerprint:
            stale_reason = "证据已变化：接受记录绑定的证据快照已过期，需要重新确认"
        else:
            accepted_valid = True
    return {
        "project_id": project_id,
        "seed_type": project.get("seed_type"),
        "intent": limits["intent"],
        "thresholds": limits,
        "external_items": external_items,
        "independent_sources": independent,
        "official_sources": official,
        "blockers": blockers,
        "blocked": bool(blockers) and not accepted_valid,
        "accepted": accepted_valid,
        "accepted_stale": bool(accepted) and not accepted_valid,
        "stale_reason": stale_reason,
        "accepted_at": accepted.get("at") if accepted_valid else None,
        "accepted_note": accepted.get("note") if accepted_valid else None,
        "accepted_gaps": accepted.get("gaps") if accepted else [],
    }


def accept_gap(project_id: str, note: str = "") -> Dict[str, Any]:
    project = load_project(project_id)
    info = gate(project_id)
    if not info["blockers"]:
        return {"accepted": False, "message": "证据已达标，不需要接受缺口", "gate": info}
    project["accepted_gaps"] = {
        "gaps": info["blockers"],
        "note": clean_text(note, 300),
        "at": iso(now_utc()),
        "external_items": info["external_items"],
        "fingerprint": _evidence_fingerprint(project_id, info["blockers"]),
    }
    save_project(project)
    return {
        "accepted": True,
        "message": "已记录缺口接受；选题生成将继续，缺口仍会显示在 coverage 和 review 中",
        "gate": gate(project_id),
    }


def run_research(
    project_id: str,
    preview: bool = False,
    sources: str = "auto",
    days: int = 30,
    max_items: int = 60,
    add_urls: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    project = load_project(project_id)
    if (project.get("intake") or {}).get("status") != "confirmed":
        raise ValueError("任务卡尚未确认；先运行 folovo confirm-task " + project_id)
    queries = plan_queries(project)
    if preview:
        queries = queries[:3]
        max_items = min(max_items, 15)
    results = fetch_all(
        terms=queries,
        days=days,
        limit=max_items,
        sources=resolve_sources(sources, days),
        per_source=min(max_items, 30),
    )
    items: List[Dict[str, Any]] = []
    source_rows = []
    for result in results:
        items.extend(result.items)
        source_rows.append(
            {
                "source_id": result.source_id,
                "count": len(result.items),
                "elapsed_ms": result.elapsed_ms,
                "warnings": result.warnings,
                "error": result.error,
            }
        )
    seed_item = _seed_item(project)
    if seed_item:
        items.insert(0, seed_item)
    for url in add_urls or []:
        try:
            article = fetch_article(url)
            item = _web_item(article)
            if item:
                items.append(item)
        except Exception:
            continue
    unique = dedupe(items)
    items = rank_items(unique, queries, half_life_days=14.0)
    for item in items:
        if (item.get("source") or {}).get("id") == "seed":
            item["rank_score"] = max(float(item.get("rank_score", 0)), 95.0)
    items = sorted(items, key=lambda item: (item.get("rank_score", 0), item.get("published_at") or ""), reverse=True)[:max_items]
    _assign_evidence(items)
    _save_sources(project_id, items)
    write_jsonl(project_id, "items.jsonl", items)

    entities = _entities_from_items(project, items)
    write_json(project_id, "entities.json", entities)
    facts = _facts_from_items(items, entities)
    write_jsonl(project_id, "facts.jsonl", facts)
    write_json(
        project_id,
        "queries.json",
        {"queries": queries, "preview": preview, "sources": sources, "days": days},
    )
    cov = coverage(project_id)
    write_json(project_id, "coverage.json", cov)
    _db_save_research(project_id, items, facts, entities)
    project = load_project(project_id)
    project["status"] = "research_ready"
    save_project(project)
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.research.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "research", "stage_id": "research",
                             "source_count": len(source_rows), "record_count": len(items),
                             "record_count_bucket": (
                                 "0" if len(items) <= 0 else "1-9" if len(items) < 10 else
                                 "10-99" if len(items) < 100 else "100-999" if len(items) < 1000 else "1000+")})
    return {
        "project": project,
        "queries": queries,
        "items": items,
        "facts": facts,
        "entities": entities,
        "coverage": cov,
        "sources": source_rows,
        "preview": preview,
    }


def search_plan(project_id: str, limit: int = 8) -> Dict[str, Any]:
    project = load_project(project_id)
    queries = plan_queries(project)[:limit]
    seed_type = project.get("seed_type", "unknown")
    purposes = {
        "article": ["种子文章的核心实体", "引用/参考来源", "后续报道", "反方/争议", "背景"],
        "product": ["官方产品页", "定价/发布", "评测/对比", "竞品", "用户反馈/争议"],
        "company": ["官网/About", "融资/财报", "产品线", "关键人物", "风险/诉讼"],
        "event": ["官方通报", "时间线", "独立报道", "当事人回应", "影响/后续"],
        "text": ["主题相关", "背景/定义", "最新进展", "反方/风险", "案例/数据"],
    }.get(seed_type, ["主题相关", "最新进展", "背景", "反方/风险"])
    plan = []
    for index, query in enumerate(queries):
        plan.append(
            {
                "query": query,
                "purpose": purposes[index % len(purposes)],
                "source_hint": "official" if index == 0 else ("media" if index < 3 else "community/counter"),
            }
        )
    return {
        "project_id": project_id,
        "seed_type": seed_type,
        "queries": plan,
        "instructions": (
            "Use the host agent's own WebSearch/WebFetch or browser search. "
            "Do not require a paid search API. Prefer official/first-party pages, then reputable media, then community. "
            "Collect 3-8 URLs; skip login/paywall pages; pass the URLs to folovo add-sources."
        ),
        "existing_urls": [item.get("url") for item in read_jsonl(project_id, "items.jsonl") if item.get("url")],
    }


def add_sources(project_id: str, urls: Iterable[str], kind: str = "web_article") -> Dict[str, Any]:
    project = load_project(project_id)
    if (project.get("intake") or {}).get("status") != "confirmed":
        raise ValueError("任务卡尚未确认；先运行 folovo confirm-task " + project_id)
    existing_items = read_jsonl(project_id, "items.jsonl")
    existing_urls = {canonical_url(item.get("url") or item.get("url_page") or "") for item in existing_items}
    added: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    reclassified = 0
    for url in urls:
        canonical = canonical_url(url)
        if canonical and canonical in existing_urls:
            if kind in ("official", "media", "community"):
                for item in existing_items:
                    if canonical_url(item.get("url") or item.get("url_page") or "") == canonical:
                        source = item.setdefault("source", {})
                        source["kind"] = kind
                        source["name"] = {"official": "官方", "media": "媒体", "community": "社区"}[kind]
                        source["weight"] = 1.1 if kind == "official" else 1.0
                        reclassified += 1
            continue
        try:
            article = fetch_article(url)
            item = _web_item(article, kind=kind)
            if not item:
                failed.append({"url": url, "error": "无法提取正文"})
                continue
            added.append(item)
            if canonical:
                existing_urls.add(canonical)
        except Exception as exc:  # noqa: BLE001 - one URL must not kill the batch
            failed.append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
    items = dedupe(existing_items + added)
    _assign_evidence(items)
    write_jsonl(project_id, "items.jsonl", items)
    entities = _entities_from_items(project, items)
    write_json(project_id, "entities.json", entities)
    facts = _facts_from_items(items, entities)
    write_jsonl(project_id, "facts.jsonl", facts)
    cov = coverage(project_id)
    write_json(project_id, "coverage.json", cov)
    _db_save_research(project_id, items, facts, entities)
    return {"added": len(added), "reclassified": reclassified, "failed": failed, "items": len(items), "coverage": cov}


FACT_PACK_SCHEMA = "resovo.scientific-fact-pack/1"
#: Only claims Resovo itself marks as supported or verified enter the evidence pool.
FACT_PACK_ACCEPTED_STATUSES = ("supported", "verified")


def _fact_pack_item(pack: Dict[str, Any], fact: Dict[str, Any], path: str) -> Dict[str, Any]:
    claim = str(fact.get("claim") or "").strip()
    claim_id = str(fact.get("claim_id") or "")
    source_project = str(pack.get("project_id") or Path(path).stem)
    identity = source_project + "\n" + claim_id
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()
    content_hash = hashlib.sha256(json.dumps({
        key: fact.get(key) for key in (
            "claim", "status", "scope", "conditions", "limitations",
            "evidence_classes", "evidence_ids", "artifact_version", "release_policy",
        )
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    conditions = [str(c) for c in fact.get("conditions") or []]
    limitations = [str(x) for x in fact.get("limitations") or []]
    body = claim
    if conditions:
        body += "\n\n适用条件：" + "；".join(conditions)
    if limitations:
        body += "\n\n证据边界：" + "；".join(limitations)
    return {
        "id": "fact-" + digest[:12],
        "source": {
            "kind": "scientific_fact",
            "name": "科研事实包",
            "weight": 1.0,
            "fact_pack": path,
            "project_id": source_project,
            "claim_id": claim_id,
            "status": str(fact.get("status") or ""),
            "evidence_classes": [str(c) for c in fact.get("evidence_classes") or []],
            "evidence_ids": [str(e) for e in fact.get("evidence_ids") or []],
            "scope": str(fact.get("scope") or ""),
            "conditions": conditions,
            "limitations": limitations,
        },
        "title": clean_text(claim, 300),
        "title_original": None,
        "summary": clean_text(body, 900),
        "content_excerpt": clean_text(body, 1500),
        "url": "resovo-fact-pack://%s/%s" % (source_project, claim_id),
        "url_page": path,
        "author": None,
        "published_at": pack.get("generated_at"),
        "fetched_at": iso(now_utc()),
        "lang": "zh",
        "category": "other",
        "tags": ["fact_pack"],
        "native": {"score": None, "score_kind": "fact_pack", "content_hash": content_hash},
        "query": {},
        "rank_score": 95.0,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
        "published_at_estimated": False,
    }


def add_fact_pack(project_id: str, path: str) -> Dict[str, Any]:
    """Synchronize a ``resovo.scientific-fact-pack/1`` into the active evidence pool.

    Source project plus claim ID identifies a conclusion. Changed content or
    boundaries supersede the active item and preserve the old item in history;
    explicit exclusions retract active material. Missing items in an incremental
    pack stay unchanged. The pack's boundaries travel with every fact and are
    repeated in its text; packs without those fields are rejected as a whole.
    """
    project = load_project(project_id)
    if (project.get("intake") or {}).get("status") != "confirmed":
        raise ValueError("任务卡尚未确认；先运行 folovo confirm-task " + project_id)
    pack_path = Path(path).expanduser()
    try:
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取科研事实包 %s：%s" % (pack_path, exc)) from exc
    if not isinstance(pack, dict) or pack.get("schema") != FACT_PACK_SCHEMA:
        raise ValueError("不是 %s 文档" % FACT_PACK_SCHEMA)
    facts = pack.get("facts")
    excluded = pack.get("excluded_unverified_claim_ids") or []
    if not isinstance(facts, list) or not isinstance(excluded, list) or (not facts and not excluded):
        raise ValueError("科研事实包没有 facts 或明确撤回项")
    for index, fact in enumerate(facts):
        for field in ("scope", "conditions", "evidence_classes", "limitations", "claim_id", "claim", "status"):
            if field not in fact:
                raise ValueError("facts[%d] 缺少必填字段 %s；事实包必须携带证据边界" % (index, field))

    existing_items = read_jsonl(project_id, "items.jsonl")
    source_project = str(pack.get("project_id") or pack_path.stem)
    replacements: Dict[tuple[str, str], Dict[str, Any]] = {}
    withdrawn: set[tuple[str, str]] = {
        (source_project, str(claim_id)) for claim_id in excluded if str(claim_id or "").strip()
    }
    refused: List[Dict[str, str]] = []
    for fact in facts:
        status = str(fact.get("status") or "").lower()
        claim_id = str(fact.get("claim_id") or "")
        if status not in FACT_PACK_ACCEPTED_STATUSES:
            refused.append({"claim_id": claim_id, "status": status,
                            "reason": "only supported/verified claims are evidence"})
            if claim_id:
                withdrawn.add((source_project, claim_id))
            continue
        replacements[(source_project, claim_id)] = _fact_pack_item(pack, fact, str(pack_path))

    def current_key(item: Dict[str, Any]) -> tuple[str, str]:
        source = item.get("source") or {}
        if source.get("kind") != "scientific_fact":
            return "", ""
        claim_id = str(source.get("claim_id") or "")
        old_project = str(source.get("project_id") or "")
        if not old_project and Path(str(source.get("fact_pack") or "")).name == pack_path.name:
            old_project = source_project
        return old_project, claim_id

    history = read_jsonl(project_id, "fact-pack-history.jsonl")
    items: List[Dict[str, Any]] = []
    added: List[Dict[str, Any]] = []
    updated: List[Dict[str, Any]] = []
    unchanged: List[Dict[str, Any]] = []
    retracted: List[str] = []
    handled: set[tuple[str, str]] = set()
    for old in existing_items:
        key = current_key(old)
        if key in withdrawn:
            retracted.append(key[1])
            history.append({"event": "retracted", "at": pack.get("generated_at"), "item": old})
            continue
        if key in replacements:
            handled.add(key)
            new = replacements[key]
            if (old.get("native") or {}).get("content_hash") == (new.get("native") or {}).get("content_hash"):
                items.append(old)
                unchanged.append(old)
            else:
                history.append({"event": "superseded", "at": pack.get("generated_at"), "item": old,
                                "replacement_id": new["id"]})
                items.append(new)
                updated.append(new)
            continue
        items.append(old)
    for key, item in replacements.items():
        if key not in handled and key not in withdrawn:
            items.append(item)
            added.append(item)
    if history:
        write_jsonl(project_id, "fact-pack-history.jsonl", history)

    regular_items = [i for i in items if (i.get("source") or {}).get("kind") != "scientific_fact"]
    scientific_items = [i for i in items if (i.get("source") or {}).get("kind") == "scientific_fact"]
    items = dedupe(regular_items) + scientific_items
    _assign_evidence(items)
    write_jsonl(project_id, "items.jsonl", items)
    entities = _entities_from_items(project, items)
    write_json(project_id, "entities.json", entities)
    facts_out = _facts_from_items(items, entities)
    write_jsonl(project_id, "facts.jsonl", facts_out)
    cov = coverage(project_id)
    write_json(project_id, "coverage.json", cov)
    _db_save_research(project_id, items, facts_out, entities)
    return {"added": len(added), "updated": len(updated), "unchanged": len(unchanged),
            "retracted": sorted(set(retracted)), "refused": refused, "fact_pack": pack.get("generated_at"),
            "items": len(items), "coverage": cov}


def _fact_pack_command(args) -> int:
    result = add_fact_pack(args.project, args.path)
    print("已同步科研事实包：新增 %d 条，更新 %d 条，撤回 %d 条，拒绝 %d 条，当前证据 %d 条" % (
        result["added"], result["updated"], len(result["retracted"]), len(result["refused"]), result["items"]))
    for row in result["refused"]:
        print("  拒绝 %s（status=%s）：%s" % (row["claim_id"], row["status"], row["reason"]))
    return 0


def register_fact_pack_subcommand(sub) -> None:
    """Attach ``add-fact-pack`` to the research subparsers (kept out of cli.py's size budget)."""
    fact_pack = sub.add_parser("add-fact-pack", help="导入 Resovo 科研事实包（resovo.scientific-fact-pack/1）作为带边界的证据")
    fact_pack.add_argument("project")
    fact_pack.add_argument("--path", required=True)
    fact_pack.set_defaults(func=_fact_pack_command)


def add_source(project_id: str, url: str, kind: str = "web_article") -> Dict[str, Any]:
    result = add_sources(project_id, [url], kind=kind)
    if result.get("added", 0) == 0 and not result.get("reclassified"):
        raise RuntimeError("无法从该 URL 提取正文或 URL 已存在")
    return result
