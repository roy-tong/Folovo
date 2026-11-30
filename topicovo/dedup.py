from __future__ import annotations

import re
from typing import Dict, List, Tuple

from .normalize import CJK_RE, SPACE_RE, canonical_url

try:
    from rapidfuzz.fuzz import token_set_ratio as _token_set_ratio  # type: ignore
except ImportError:
    _token_set_ratio = None

PUNCT_RE = re.compile(r"[^\w\u3400-\u4dbf\u4e00-\u9fff]+", re.U)


def _title_key(title: str) -> str:
    text = PUNCT_RE.sub("", (title or "").lower())
    return SPACE_RE.sub("", text)


def _bigrams(text: str) -> set:
    compact = _title_key(text)
    if not compact:
        return set()
    if CJK_RE.search(compact):
        return {compact[i : i + 2] for i in range(len(compact) - 1)}
    words = [word for word in re.split(r"\s+", (text or "").lower()) if word]
    return set(words)


def similar_titles(left: str, right: str, threshold: float = 0.82) -> bool:
    a_key, b_key = _title_key(left), _title_key(right)
    if not a_key or not b_key:
        return False
    if a_key == b_key:
        return True
    if min(len(a_key), len(b_key)) / max(len(a_key), len(b_key)) < 0.55:
        return False
    a_set, b_set = _bigrams(left), _bigrams(right)
    if not a_set or not b_set:
        return False
    union = a_set | b_set
    if not union:
        return False
    if len(a_set & b_set) / len(union) >= threshold:
        return True
    if _token_set_ratio is not None and not CJK_RE.search(a_key):
        try:
            return _token_set_ratio(left, right) >= threshold * 100
        except Exception:
            return False
    return False


def _quality(item: Dict) -> Tuple:
    source = item.get("source", {})
    native = item.get("native", {})
    score = native.get("score")
    try:
        native_score = float(score) if score is not None else 0.0
    except (TypeError, ValueError):
        native_score = 0.0
    return (
        float(source.get("weight", 1.0) or 1.0),
        native_score,
        len(item.get("summary", "") or ""),
        len(item.get("title", "") or ""),
    )


def _merge(primary: Dict, duplicate: Dict) -> None:
    if primary is duplicate:
        return
    seen = primary.setdefault("also_seen_in", [])
    duplicate_source = duplicate.get("source", {})
    duplicate_id = duplicate_source.get("id")
    if duplicate_id and duplicate_id != primary.get("source", {}).get("id") and duplicate_id not in seen:
        seen.append(duplicate_id)
    primary["duplicate_count"] = int(primary.get("duplicate_count", 1)) + 1
    if len(duplicate.get("summary", "")) > len(primary.get("summary", "")):
        primary["summary"] = duplicate["summary"]
    if not primary.get("title_original") and duplicate.get("title_original"):
        primary["title_original"] = duplicate["title_original"]
    for tag in duplicate.get("tags", []):
        if tag not in primary.setdefault("tags", []):
            primary["tags"].append(tag)
    native = primary.setdefault("native", {})
    other_native = duplicate.get("native", {})
    story_ids = native.setdefault("story_ids", [])
    for key in ("story_id", "story_public_id"):
        value = other_native.get(key)
        if value and value not in story_ids:
            story_ids.append(value)
    source_counts = native.setdefault("source_counts", [])
    other_count = other_native.get("source_count")
    if isinstance(other_count, int) and other_count not in source_counts:
        source_counts.append(other_count)


def dedupe(items: List[Dict]) -> List[Dict]:
    if not items:
        return []

    by_url: Dict[str, Dict] = {}
    for item in sorted(items, key=_quality, reverse=True):
        url = canonical_url(item.get("url") or item.get("url_page") or item.get("id")) or item.get("url", "")
        if url and url in by_url:
            _merge(by_url[url], item)
        elif url:
            by_url[url] = item

    unique: List[Dict] = []
    for item in sorted(by_url.values(), key=_quality, reverse=True):
        merged = False
        for existing in unique:
            if existing is item:
                continue
            if similar_titles(existing.get("title", ""), item.get("title", "")):
                _merge(existing, item)
                merged = True
                break
        if not merged:
            unique.append(item)

    for item in unique:
        item["cluster_id"] = item.get("id", "")
        item["duplicate_count"] = int(item.get("duplicate_count", 1))
    return unique
