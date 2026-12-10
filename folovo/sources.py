from __future__ import annotations

import io
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote, urlencode, urlsplit

from .cache import fetch_cached
from .normalize import (
    CJK_RE,
    build_item,
    clean_text,
    now_utc,
    parse_datetime,
    term_match,
)
from .schema import make_source

AIHOT_BASE = "https://aihot.news"
RADAR_BASE = "https://news.learnprompt.pro/data"

@dataclass
class SourceResult:
    source_id: str
    items: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None
    elapsed_ms: int = 0
    requests: int = 0


SOURCE_REGISTRY: Dict[str, Dict[str, Any]] = {
    "aihot": {
        "id": "aihot",
        "name": "AIHOT",
        "kind": "curated_api",
        "lang": "zh",
        "weight": 1.15,
        "description": "中文 AI 精选与事件聚合；关键词检索 7 天内条目，附分数、推荐理由和原文链接",
    },
    "radar": {
        "id": "radar",
        "name": "AI News Radar",
        "kind": "archive_json",
        "lang": "mixed",
        "weight": 1.10,
        "description": "24,000+ 条 AI 资讯归档，含中文 AI 媒体、小红书/抖音、WaytoAGI、AIbase",
    },
    "reports": {
        "id": "reports",
        "name": "AIHOT 日报归档",
        "kind": "report_archive",
        "lang": "zh",
        "weight": 1.15,
        "description": "AIHOT 日报归档，最多 180 期；按关键词回补 7 天以上历史",
    },
    "rss": {
        "id": "rss",
        "name": "中文/英文 RSS",
        "kind": "rss",
        "lang": "mixed",
        "weight": 1.0,
        "description": "量子位、InfoQ、钛媒体、爱范儿、少数派、雷峰网，以及可扩展的自定义 feed",
    },
    "arxiv": {
        "id": "arxiv",
        "name": "arXiv",
        "kind": "paper_api",
        "lang": "en",
        "weight": 1.05,
        "description": "论文元数据与摘要；中文关键词需要 --en 英文别名",
    },
    "hn": {
        "id": "hn",
        "name": "Hacker News",
        "kind": "forum_api",
        "lang": "en",
        "weight": 0.90,
        "description": "技术社区讨论与热度；中文关键词需要 --en 英文别名",
    },
}

FEEDS: List[Dict[str, Any]] = [
    {"id": "qbitai", "name": "量子位", "url": "https://www.qbitai.com/feed", "lang": "zh", "weight": 1.0},
    {"id": "infoq", "name": "InfoQ 中文", "url": "https://www.infoq.cn/feed", "lang": "zh", "weight": 0.95},
    {"id": "tmtpost", "name": "钛媒体", "url": "https://www.tmtpost.com/rss.xml", "lang": "zh", "weight": 0.95},
    {"id": "ifanr", "name": "爱范儿", "url": "https://www.ifanr.com/feed", "lang": "zh", "weight": 0.95},
    {"id": "sspai", "name": "少数派", "url": "https://sspai.com/feed", "lang": "zh", "weight": 0.90},
    {"id": "leiphone", "name": "雷峰网", "url": "https://www.leiphone.com/feed", "lang": "zh", "weight": 0.95},
    {"id": "techcrunch-ai", "name": "TechCrunch AI", "url": "https://techcrunch.com/category/artificial-intelligence/feed/", "lang": "en", "weight": 1.0},
    {"id": "the-decoder", "name": "The Decoder", "url": "https://the-decoder.com/feed/", "lang": "en", "weight": 0.95},
]


def source_ids() -> List[str]:
    return list(SOURCE_REGISTRY.keys())


def _registry_source(source_id: str) -> Dict[str, Any]:
    row = SOURCE_REGISTRY[source_id]
    return make_source(
        source_id=row["id"],
        name=row["name"],
        kind=row["kind"],
        lang=row.get("lang", "mixed"),
        weight=float(row.get("weight", 1.0)),
    )


def resolve_sources(value: str, days: int = 7) -> List[str]:
    raw = (value or "auto").strip().lower()
    if raw in ("auto", "all"):
        base = ["aihot", "radar", "rss", "arxiv", "hn"]
        if raw == "all" or days > 7:
            base.insert(1, "reports")
        return base
    if raw in ("zh", "cn", "chinese"):
        base = ["aihot", "radar", "rss"]
        if days > 7:
            base.insert(1, "reports")
        return base
    parts = [part.strip() for part in re.split(r"[,，\s]+", raw) if part.strip()]
    return [part for part in parts if part in SOURCE_REGISTRY]


def _json_or_none(resp) -> Optional[Any]:
    try:
        return resp.json()
    except (ValueError, TypeError):
        return None


def _aihot_item(row: Dict[str, Any], source: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    links = row.get("links") or {}
    return build_item(
        source=source,
        title=row.get("title"),
        title_original=row.get("originalTitle"),
        summary=row.get("summary"),
        url=links.get("original") or links.get("aihot"),
        url_page=links.get("aihot"),
        published_at=row.get("publishedAt"),
        native={
            "score": row.get("score"),
            "score_kind": "aihot_score",
            "reason": row.get("reason"),
            "selected": row.get("selected"),
            "native_category": row.get("category"),
            "discovered_at": row.get("discoveredAt"),
        },
        category_hint=row.get("category", ""),
    )


def _query_variants(term: str) -> List[str]:
    variants = [term]
    compact = re.sub(r"\s+", "", term)
    if compact and compact != term:
        variants.append(compact)
    return variants[:2]


def _collect_aihot_items(
    term: str,
    window: str,
    limit: int,
    source: Dict[str, Any],
    result: SourceResult,
    seen: set,
) -> None:
    params = {
        "mode": "all",
        "window": window,
        "q": term,
        "limit": min(100, max(10, limit)),
        "by": "published",
        "lang": "zh",
    }
    url = f"{AIHOT_BASE}/api/v1/items?{urlencode(params)}"
    resp = fetch_cached(url, ttl_seconds=300)
    result.requests += 1
    if resp.status != 200:
        result.warnings.append(f"AIHOT items「{term}」失败：{resp.error or resp.status}")
        return
    data = _json_or_none(resp)
    if not isinstance(data, dict):
        result.warnings.append(f"AIHOT items「{term}」返回非 JSON")
        return
    for row in data.get("items", []):
        item = _aihot_item(row, source)
        if item and item["id"] not in seen:
            seen.add(item["id"])
            result.items.append(item)
    if resp.stale:
        result.warnings.append("AIHOT items 使用了本地过期缓存。")


def fetch_aihot(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    deep: bool = True,
    **_: Any,
) -> SourceResult:
    result = SourceResult("aihot")
    source = _registry_source("aihot")
    window = "24h" if days <= 1 else "7d"
    if days > 7:
        result.warnings.append("AIHOT 条目接口只覆盖 7 天；更长历史请用日报/周报/月报归档。")
    seen: set = set()

    for term in list(terms)[:3]:
        term = term.strip()
        if len(term) < 2:
            continue
        for variant in _query_variants(term):
            _collect_aihot_items(variant, window, limit, source, result, seen)

    # 热点事件：补事件级上下文和综述
    hot_resp = fetch_cached(f"{AIHOT_BASE}/api/v1/hot-topics", ttl_seconds=300)
    result.requests += 1
    hot_matches: List[Dict[str, Any]] = []
    if hot_resp.status == 200:
        hot_data = _json_or_none(hot_resp)
        if isinstance(hot_data, dict):
            for row in hot_data.get("items", [])[:10]:
                if any(term_match(row.get("title", ""), term) for term in terms):
                    hot_matches.append(row)
    else:
        result.warnings.append(f"AIHOT hot-topics 失败：{hot_resp.error or hot_resp.status}")

    story_budget = 2 if deep else 0
    for row in hot_matches[:4]:
        links = row.get("links") or {}
        story_id = row.get("storyPublicId")
        source_count = row.get("sourceCount")
        participant_count = row.get("participantCount")
        summary = (
            f"多源共同报道：{source_count} 家独立来源，{participant_count} 个参与方。"
            if source_count
            else ""
        )
        item = build_item(
            source=source,
            title=row.get("title"),
            summary=summary,
            url=links.get("original") or links.get("aihot"),
            url_page=links.get("story") or links.get("aihot"),
            published_at=row.get("latestAt"),
            native={
                "score": None,
                "score_kind": "aihot_hot",
                "story_id": story_id,
                "source_count": source_count,
                "signal_count": row.get("signalCount"),
                "participant_count": participant_count,
            },
            category_hint="industry",
        )
        if not item:
            continue
        if story_id and story_budget > 0:
            story_resp = fetch_cached(
                f"{AIHOT_BASE}/api/v1/stories/{quote(str(story_id))}",
                ttl_seconds=600,
            )
            result.requests += 1
            story_budget -= 1
            story_data = _json_or_none(story_resp) if story_resp.status == 200 else None
            if isinstance(story_data, dict):
                story = story_data.get("story") or {}
                digest = clean_text(story.get("digest"), 900)
                if digest:
                    item["summary"] = digest
                item["native"]["story_digest"] = digest or None
                item["native"]["report_count"] = story.get("reportCount")
        if item["id"] not in seen:
            seen.add(item["id"])
            result.items.append(item)
    return result


def fetch_aihot_reports(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    **_: Any,
) -> SourceResult:
    result = SourceResult("reports")
    source = _registry_source("reports")
    max_days = min(60, max(1, days))
    if days > 60:
        result.warnings.append("AIHOT 日报回补单次最多 60 期；更长历史请分段运行。")
    list_resp = fetch_cached(
        f"{AIHOT_BASE}/api/v1/dailies?limit={max_days}",
        ttl_seconds=3600,
    )
    result.requests += 1
    if list_resp.status != 200:
        result.error = f"日报索引失败：{list_resp.error or list_resp.status}"
        return result
    data = _json_or_none(list_resp)
    entries = (data or {}).get("items", [])[:max_days] if isinstance(data, dict) else []

    for entry in entries:
        date = entry.get("date")
        if not date:
            continue
        report_resp = fetch_cached(
            f"{AIHOT_BASE}/api/v1/dailies/{quote(str(date))}",
            ttl_seconds=86400,
        )
        result.requests += 1
        if report_resp.status != 200:
            result.warnings.append(f"日报 {date} 失败：{report_resp.error or report_resp.status}")
            continue
        payload = _json_or_none(report_resp)
        report = (payload or {}).get("report", {}) if isinstance(payload, dict) else {}
        if not report:
            continue
        rows: List[Dict[str, Any]] = []
        lead = report.get("lead") or {}
        if lead.get("title"):
            rows.append(
                {
                    "title": lead.get("title"),
                    "summary": lead.get("leadParagraph") or "",
                    "links": report.get("links") or {},
                    "publishedAt": report.get("windowEnd") or date,
                    "_section": "头条",
                }
            )
        for section in report.get("sections", []):
            label = section.get("label") or ""
            for row in section.get("items", []):
                row = dict(row)
                row["_section"] = label
                rows.append(row)
        for row in report.get("flashes", []):
            row = dict(row)
            row["_section"] = "快讯"
            rows.append(row)
        for row in report.get("highlights", []):
            row = dict(row)
            row["_section"] = "亮点"
            rows.append(row)

        for row in rows:
            blob = str(row.get("title") or "") + " " + str(row.get("summary") or "")
            if not any(term_match(blob, term) for term in terms):
                continue
            links = row.get("links") or {}
            item = build_item(
                source=source,
                title=row.get("title"),
                summary=row.get("summary") or "",
                url=links.get("original") or links.get("aihot") or report.get("links", {}).get("aihot"),
                url_page=links.get("aihot") or report.get("links", {}).get("aihot"),
                published_at=row.get("publishedAt") or report.get("windowEnd") or date,
                native={
                    "score": None,
                    "score_kind": "aihot_report",
                    "report_date": date,
                    "section": row.get("_section"),
                },
                tags=[row.get("_section") or ""],
            )
            if item:
                result.items.append(item)
        if len(result.items) >= limit:
            break
    return result


def _radar_row(row: Dict[str, Any], source: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = row.get("title") or row.get("title_zh") or row.get("title_en") or row.get("title_original")
    summary = row.get("summary") or row.get("description") or ""
    if not summary:
        bits = []
        if row.get("ai_label"):
            bits.append(f"标签：{row['ai_label']}")
        if row.get("source_tier_label"):
            bits.append(f"信源层级：{row['source_tier_label']}")
        summary = "；".join(bits)
    return build_item(
        source=source,
        title=title,
        title_original=row.get("title_original") or row.get("title_en"),
        summary=summary,
        url=row.get("url") or row.get("primary_url"),
        url_page=row.get("primary_url") or row.get("url"),
        published_at=row.get("published_at") or row.get("first_seen_at"),
        native={
            "score": row.get("ai_score"),
            "score_kind": "radar_ai_score",
            "ai_label": row.get("ai_label"),
            "source_tier": row.get("source_tier"),
            "site_id": row.get("site_id"),
            "site_name": row.get("site_name"),
            "story_id": row.get("story_id"),
        },
        category_hint=row.get("ai_label", ""),
        tags=[row.get("ai_label"), row.get("source_tier_label")],
    )


def fetch_radar(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    **_: Any,
) -> SourceResult:
    result = SourceResult("radar")
    source = _registry_source("radar")
    cutoff = now_utc() - timedelta(days=max(1, days))
    data: Optional[Dict[str, Any]] = None

    for path, ttl in (("archive.json", 6 * 3600), ("latest-24h-all.json", 900), ("daily-brief.json", 900)):
        resp = fetch_cached(f"{RADAR_BASE}/{path}", ttl_seconds=ttl)
        result.requests += 1
        if resp.status == 200:
            payload = _json_or_none(resp)
            if isinstance(payload, dict):
                data = payload
                if path != "archive.json":
                    result.warnings.append(f"radar 归档不可用，降级到 {path}。")
                break
        result.warnings.append(f"radar {path} 失败：{resp.error or resp.status}")

    if not data:
        result.error = "AI News Radar 数据不可用"
        return result

    rows = data.get("items") or data.get("items_all") or []
    for row in rows:
        published = row.get("published_at") or row.get("first_seen_at")
        parsed = parse_datetime(published)
        if parsed and parsed < cutoff:
            continue
        blob = " ".join(
            str(row.get(key) or "")
            for key in ("title", "title_zh", "title_en", "title_original", "summary", "description")
        )
        if not any(term_match(blob, term) for term in terms):
            continue
        item = _radar_row(row, source)
        if item:
            result.items.append(item)
        if len(result.items) >= limit:
            break
    return result


def _feed_entries(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"title": row.get("title", ""), "link": row.get("link") or row.get("url", ""),
             "summary": row.get("summary", ""),
             "published": row.get("published") or row.get("published_at") or row.get("updated", ""),
             "author": row.get("author", ""), "categories": row.get("categories", [])}
            for row in rows]


def _stdlib_feed(text: str) -> List[Dict[str, Any]]:
    def local(tag):
        return str(tag).rsplit("}", 1)[-1].lower()
    def value(node, names):
        for child in list(node):
            if local(child.tag) in names:
                return "".join(child.itertext()).strip() or str(child.get("href") or "")
        return ""
    try:
        root = ET.fromstring(text)
        nodes = [node for node in root.iter() if local(node.tag) in ("item", "entry")]
    except ET.ParseError:
        return []
    return _feed_entries([{"title": value(node, ("title",)),
                           "url": value(node, ("link", "guid", "id")),
                           "summary": value(node, ("description", "summary", "content")),
                           "published": value(node, ("pubdate", "published", "updated", "date")),
                           "author": value(node, ("author", "creator"))}
                          for node in nodes])


def parse_feed(text: str) -> List[Dict[str, Any]]:
    from . import knowledge
    shared = knowledge.shared_acquisition()
    if shared is not None and callable(getattr(shared, "parse_feed", None)):
        try:
            return _feed_entries(shared.parse_feed(text)["items"])
        except (ValueError, TypeError):
            return []
    try:
        import feedparser  # type: ignore
        parsed = feedparser.parse(text)
        return _feed_entries(list(getattr(parsed, "entries", None) or []))
    except (ImportError, ValueError, TypeError):
        return _stdlib_feed(text)


class _CachedHTTPResponse(io.BytesIO):
    def __init__(self, response):
        super().__init__(response.body)
        self.headers = response.headers
        self._url = response.url

    def geturl(self):
        return self._url


def _shared_feed(feed: Dict[str, Any]):
    from . import knowledge
    shared = knowledge.shared_acquisition()
    if shared is None or not callable(getattr(shared, "fetch_rss", None)):
        return None

    def opener(_request, timeout):
        response = fetch_cached(feed["url"], ttl_seconds=1800, timeout=timeout)
        if response.status != 200:
            raise ValueError("feed HTTP %s: %s" % (response.status, response.error or "failed"))
        return _CachedHTTPResponse(response)

    return shared.fetch_rss(feed["url"], access_basis="registered public RSS/Atom feed",
                            source=feed["id"], opener=opener)


def _shared_hn(query: str, limit: int):
    from . import knowledge
    shared = knowledge.shared_acquisition()
    if shared is None or not callable(getattr(shared, "fetch_hn_search", None)):
        return None

    def opener(request, timeout):
        response = fetch_cached(request.full_url, ttl_seconds=1800, timeout=timeout)
        if response.status != 200:
            raise ValueError("HN HTTP %s: %s" % (response.status, response.error or "failed"))
        return _CachedHTTPResponse(response)

    return shared.fetch_hn_search(query, limit=limit, sort_by_date=True, opener=opener)


def _feed_source(feed: Dict[str, Any]) -> Dict[str, Any]:
    return make_source(
        source_id=f"rss:{feed['id']}",
        name=feed["name"],
        kind="rss",
        lang=feed.get("lang", "mixed"),
        weight=float(feed.get("weight", 1.0)),
    )


def fetch_rss(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    feeds: Optional[Sequence[str]] = None,
    **_: Any,
) -> SourceResult:
    result = SourceResult("rss")
    feed_list: List[Dict[str, Any]] = []
    for index, item in enumerate(feeds or [], start=1):
        if isinstance(item, dict):
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            feed_list.append(
                {
                    "id": str(item.get("id") or f"custom-{index}"),
                    "name": str(item.get("name") or url),
                    "url": url,
                    "lang": str(item.get("lang") or "mixed"),
                    "weight": float(item.get("weight", 0.95) or 0.95),
                }
            )
        else:
            url = str(item).strip()
            if not url:
                continue
            host = urlsplit(url).netloc.lower() or f"feed-{index}"
            feed_list.append(
                {
                    "id": f"custom-{index}",
                    "name": f"自定义：{host}",
                    "url": url,
                    "lang": "mixed",
                    "weight": 0.95,
                }
            )
    feed_list.extend(FEEDS)

    cutoff = now_utc() - timedelta(days=max(1, days))
    for feed in feed_list:
        result.requests += 1
        try:
            acquired = _shared_feed(feed)
            if acquired is not None:
                entries = _feed_entries(acquired["metadata"]["items"])
            else:
                resp = fetch_cached(feed["url"], ttl_seconds=1800)
                if resp.status != 200:
                    result.warnings.append(f"{feed['name']} 失败：{resp.error or resp.status}")
                    continue
                entries = parse_feed(resp.text())
        except (OSError, ValueError) as exc:
            result.warnings.append(f"{feed['name']} 失败：{exc}")
            continue
        if not entries:
            result.warnings.append(f"{feed['name']} 没有解析出条目（可能不是 RSS/Atom）")
            continue
        source = _feed_source(feed)
        matched = 0
        for entry in entries:
            blob = " ".join(str(entry.get(key) or "") for key in ("title", "summary"))
            if not any(term_match(blob, term) for term in terms):
                continue
            parsed = parse_datetime(entry.get("published"))
            if parsed and parsed < cutoff:
                continue
            item = build_item(
                source=source,
                title=entry.get("title"),
                summary=entry.get("summary"),
                url=entry.get("link"),
                published_at=entry.get("published"),
                author=entry.get("author"),
                tags=entry.get("categories", []),
                native={"score": None, "score_kind": "rss"},
            )
            if item:
                result.items.append(item)
                matched += 1
        if matched == 0:
            result.warnings.append(f"{feed['name']} 近 {days} 天没有命中关键词")
    return result


def fetch_arxiv(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    **_: Any,
) -> SourceResult:
    result = SourceResult("arxiv")
    source = _registry_source("arxiv")
    query = (en_query or " ".join(terms)).strip()
    if not query or CJK_RE.search(query):
        result.warnings.append("arXiv 跳过：中文关键词请用 --en 提供英文别名。")
        return result
    params = {
        "search_query": f'all:"{query}"',
        "start": 0,
        "max_results": max(1, min(50, limit)),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"https://export.arxiv.org/api/query?{urlencode(params)}"
    resp = fetch_cached(url, ttl_seconds=3600)
    result.requests += 1
    if resp.status != 200:
        result.error = resp.error or f"HTTP {resp.status}"
        return result
    entries = parse_feed(resp.text())
    cutoff = now_utc() - timedelta(days=max(1, days))
    for entry in entries:
        parsed = parse_datetime(entry.get("published"))
        if parsed and parsed < cutoff:
            continue
        item = build_item(
            source=source,
            title=entry.get("title"),
            summary=entry.get("summary"),
            url=entry.get("link"),
            published_at=entry.get("published"),
            author=entry.get("author"),
            tags=entry.get("categories", []),
            native={"score": None, "score_kind": "arxiv"},
            category_hint="paper",
        )
        if item:
            result.items.append(item)
    if not result.items:
        result.warnings.append(f"arXiv 没有命中「{query}」")
    return result


def fetch_hn(
    terms: Sequence[str],
    days: int,
    limit: int,
    en_query: Optional[str] = None,
    **_: Any,
) -> SourceResult:
    result = SourceResult("hn")
    source = _registry_source("hn")
    query = (en_query or " ".join(terms)).strip()
    if not query or CJK_RE.search(query):
        result.warnings.append("Hacker News 跳过：中文关键词请用 --en 提供英文别名。")
        return result
    records = _shared_hn(query, max(1, min(50, limit)))
    if records is not None:
        result.requests += 1
        cutoff = now_utc() - timedelta(days=max(1, days))
        for record in records:
            meta = record.get("metadata") or {}
            parsed = parse_datetime(meta.get("created_at"))
            if parsed and parsed < cutoff:
                continue
            content = str(record.get("content") or "")
            title = str(meta.get("title") or content.split("\n", 1)[0])
            summary = content[len(title):].strip() if content.startswith(title) else content
            if not summary:
                summary = "%s points, %s comments" % (
                    meta.get("points", 0), meta.get("num_comments", 0))
            item = build_item(
                source=source,
                title=title,
                summary=summary,
                url=record.get("url"),
                url_page="https://news.ycombinator.com/item?id=%s" % meta.get("object_id", ""),
                published_at=meta.get("created_at"),
                author=meta.get("author"),
                native={
                    "score": meta.get("points"),
                    "score_kind": "hn_points",
                    "hn_id": meta.get("object_id"),
                    "comments": meta.get("num_comments"),
                },
                category_hint="industry",
            )
            if item:
                result.items.append(item)
        if not result.items:
            result.warnings.append(f"Hacker News 没有命中「{query}」")
        return result
    params = {"query": query, "tags": "story", "hitsPerPage": max(1, min(50, limit))}
    url = f"https://hn.algolia.com/api/v1/search_by_date?{urlencode(params)}"
    resp = fetch_cached(url, ttl_seconds=1800)
    result.requests += 1
    if resp.status != 200:
        result.error = resp.error or f"HTTP {resp.status}"
        return result
    data = _json_or_none(resp)
    if not isinstance(data, dict):
        result.error = "Hacker News 返回非 JSON"
        return result
    cutoff = now_utc() - timedelta(days=max(1, days))
    for hit in data.get("hits", []):
        parsed = parse_datetime(hit.get("created_at"))
        if parsed and parsed < cutoff:
            continue
        item_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        story_text = clean_text(hit.get("story_text"), 400)
        summary = story_text
        if not summary:
            summary = f"{hit.get('points', 0)} points, {hit.get('num_comments', 0)} comments"
        item = build_item(
            source=source,
            title=hit.get("title"),
            summary=summary,
            url=item_url,
            url_page=f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
            published_at=hit.get("created_at"),
            author=hit.get("author"),
            native={
                "score": hit.get("points"),
                "score_kind": "hn_points",
                "hn_id": hit.get("objectID"),
                "comments": hit.get("num_comments"),
            },
            category_hint="industry",
        )
        if item:
            result.items.append(item)
    if not result.items:
        result.warnings.append(f"Hacker News 没有命中「{query}」")
    return result


ADAPTERS = {
    "aihot": fetch_aihot,
    "reports": fetch_aihot_reports,
    "radar": fetch_radar,
    "rss": fetch_rss,
    "arxiv": fetch_arxiv,
    "hn": fetch_hn,
}


def fetch_all(
    terms: Sequence[str],
    days: int,
    limit: int,
    sources: Sequence[str],
    en_query: Optional[str] = None,
    feeds: Optional[Sequence[str]] = None,
    per_source: Optional[int] = None,
) -> List[SourceResult]:
    results: List[SourceResult] = []
    for source_id in sources:
        adapter = ADAPTERS.get(source_id)
        if adapter is None:
            results.append(SourceResult(source_id, error="未知信源"))
            continue
        started = time.time()
        try:
            result = adapter(
                terms=terms,
                days=days,
                limit=per_source or limit,
                en_query=en_query,
                feeds=feeds,
            )
        except Exception as exc:  # noqa: BLE001 - one source must not kill the sweep
            result = SourceResult(source_id, error=f"{type(exc).__name__}: {exc}")
        result.elapsed_ms = int((time.time() - started) * 1000)
        results.append(result)
    return results
