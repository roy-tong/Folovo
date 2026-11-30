from __future__ import annotations

import hashlib
import html
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
TAG_RE = re.compile(r"<[^>]+>")
SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
SPACE_RE = re.compile(r"\s+")
ASCII_WORD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .+/#&_-]*$")

TRACKING_KEYS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "spm", "scm", "from", "source", "ref", "referrer", "share_token",
    "timestamp", "fbclid", "gclid", "igshid", "mc_cid", "mc_eid",
}

CATEGORY_HINTS = {
    "ai-models": "model",
    "ai-products": "product",
    "industry": "industry",
    "paper": "paper",
    "tip": "tutorial",
    "opinion": "opinion",
    "model_release": "model",
    "product_launch": "product",
    "product_update": "product",
    "funding": "funding",
    "policy": "policy",
    "research": "paper",
    "tool": "tool",
    "tutorial": "tutorial",
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def strip_html(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = SCRIPT_RE.sub(" ", text)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = ZERO_WIDTH_RE.sub("", text)
    return SPACE_RE.sub(" ", text).strip()


def clean_text(value: Any, limit: int = 0) -> str:
    text = strip_html(value)
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def canonical_url(url: Any) -> str:
    raw = (str(url) if url else "").strip()
    if not raw:
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    if not re.match(r"^https?://", raw, re.I):
        return raw
    parts = urlsplit(raw)
    host = parts.netloc.lower()
    path = re.sub(r"/+", "/", parts.path or "/")
    path = path.rstrip("/") or "/"
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=False):
        lower = key.lower()
        if lower in TRACKING_KEYS or lower.startswith("utm_"):
            continue
        query.append((key, value))
    query.sort()
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(query), ""))


def parse_datetime(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        stamp = float(value)
        if stamp > 1e12:
            stamp /= 1000.0
        try:
            return datetime.fromtimestamp(stamp, tz=timezone.utc)
        except (ValueError, OSError):
            return None
    text = str(value).strip()
    if not text:
        return None
    candidates = [text, text.replace("Z", "+00:00")]
    for candidate in candidates:
        try:
            parsed = datetime.fromisoformat(candidate)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        parsed = parsedate_to_datetime(text)
        if parsed:
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d",
        "%Y年%m月%d日",
    ):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def detect_lang(text: str) -> str:
    compact = re.sub(r"\s+", "", text or "")
    if not compact:
        return "other"
    cjk = len(CJK_RE.findall(compact))
    latin = len(re.findall(r"[A-Za-z]", compact))
    if cjk / max(1, cjk + latin) >= 0.15:
        return "zh"
    if latin / max(1, cjk + latin) >= 0.5:
        return "en"
    return "other"


def infer_category(text: str, hint: str = "") -> str:
    mapped = CATEGORY_HINTS.get((hint or "").strip().lower())
    if mapped:
        return mapped
    lowered = (text or "").lower()
    rules: List[Tuple[str, Tuple[str, ...]]] = [
        ("funding", ("融资", "估值", "收购", "ipo", "funding", "raised", "acquisition")),
        ("policy", ("监管", "政策", "法案", "合规", "regulation", "policy", "lawsuit", "版权")),
        ("paper", ("论文", "arxiv", "paper", "benchmark", "数据集", "研究", "ablation")),
        ("tutorial", ("教程", "指南", "实践", "how to", "tutorial", "guide", "上手")),
        ("opinion", ("观点", "评论", "访谈", "opinion", "essay", "interview")),
        ("model", ("模型", "model", "llm", "多模态", "开源权重", "推理")),
        ("product", ("产品", "上线", "发布", "功能", "app", "应用", "plugin", "插件")),
        ("industry", ("行业", "市场", "报告", "趋势", "industry", "market")),
    ]
    for category, words in rules:
        if any(word in lowered for word in words):
            return category
    return "other"


def make_id(source_id: str, url: str, title: str) -> str:
    seed = f"{source_id}\n{canonical_url(url)}\n{title}".encode("utf-8")
    return hashlib.sha1(seed).hexdigest()[:16]


def build_item(
    *,
    source: Dict[str, Any],
    title: Any,
    summary: Any,
    url: Any,
    published_at: Any,
    fetched_at: Optional[str] = None,
    title_original: Any = None,
    url_page: Any = None,
    author: Any = None,
    tags: Optional[Iterable[Any]] = None,
    native: Optional[Dict[str, Any]] = None,
    category_hint: str = "",
) -> Optional[Dict[str, Any]]:
    clean_title = clean_text(title, 300)
    if len(clean_title) < 2:
        return None
    canonical = canonical_url(url)
    page = str(url_page or "").strip()
    if not canonical and not page:
        return None
    published = parse_datetime(published_at)
    estimated = published is None
    if published is None:
        published = now_utc()
    clean_summary = clean_text(summary, 900)
    lang = detect_lang(clean_title + " " + clean_summary)
    category = infer_category(clean_title + " " + clean_summary, category_hint)
    tag_list: List[str] = []
    for tag in tags or []:
        text = clean_text(tag, 40)
        if text and text not in tag_list:
            tag_list.append(text)
    return {
        "id": make_id(str(source.get("id", "")), canonical or page, clean_title),
        "source": source,
        "title": clean_title,
        "title_original": clean_text(title_original, 300) or None,
        "summary": clean_summary,
        "url": canonical or page,
        "url_page": page or None,
        "author": clean_text(author, 80) or None,
        "published_at": iso(published),
        "fetched_at": fetched_at or iso(now_utc()),
        "published_at_estimated": estimated,
        "lang": lang,
        "category": category,
        "tags": tag_list[:8],
        "native": native or {},
        "query": {},
        "rank_score": 0.0,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
    }


def _ascii_pattern(token: str):
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])", re.I)


def _contains(text: str, token: str) -> bool:
    if not token:
        return False
    if ASCII_WORD_RE.match(token):
        return bool(_ascii_pattern(token).search(text))
    return token.lower() in (text or "").lower()


def term_match(text: str, term: str) -> float:
    if not text or not term:
        return 0.0
    variants = [term]
    compact = SPACE_RE.sub("", term)
    if compact and compact != term:
        variants.append(compact)
    for variant in variants:
        if variant and _contains(text, variant):
            return 1.0
    tokens = [token for token in re.split(r"[\s/]+", term) if token]
    if len(tokens) > 1 and all(_contains(text, token) for token in tokens):
        return 0.6
    return 0.0


def match_terms(text: str, terms: Iterable[str]) -> List[str]:
    return [term for term in terms if term_match(text, term) > 0]


def relevance_score(title: str, summary: str, terms: Iterable[str]) -> float:
    term_list = list(terms)
    if not term_list:
        return 0.0
    raw = 0.0
    for term in term_list:
        raw += 3.0 * term_match(title, term)
        raw += 1.0 * term_match(summary, term)
    return min(1.0, raw / (3.6 * len(term_list)))


def freshness_score(published_at: Optional[str], half_life_days: float = 7.0) -> float:
    parsed = parse_datetime(published_at)
    if parsed is None:
        return 0.45
    now = now_utc()
    age_days = max(0.0, (now - parsed).total_seconds() / 86400.0)
    return math.exp(-age_days / max(0.5, half_life_days))
