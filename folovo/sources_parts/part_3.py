from __future__ import annotations
import io
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote, urlencode, urlsplit
from folovo.cache import fetch_cached
from folovo.normalize import CJK_RE, build_item, clean_text, now_utc, parse_datetime, term_match
from folovo.schema import make_source
from dataclasses import MISSING as _LAZY_DEFAULT

def fetch_hn(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, **_: Any) -> SourceResult:
    result = SourceResult('hn')
    source = _registry_source('hn')
    query = (en_query or ' '.join(terms)).strip()
    if not query or CJK_RE.search(query):
        result.warnings.append('Hacker News 跳过：中文关键词请用 --en 提供英文别名。')
        return result
    records = _shared_hn(query, max(1, min(50, limit)))
    if records is not None:
        result.requests += 1
        cutoff = now_utc() - timedelta(days=max(1, days))
        for record in records:
            meta = record.get('metadata') or {}
            parsed = parse_datetime(meta.get('created_at'))
            if parsed and parsed < cutoff:
                continue
            content = str(record.get('content') or '')
            title = str(meta.get('title') or content.split('\n', 1)[0])
            summary = content[len(title):].strip() if content.startswith(title) else content
            if not summary:
                summary = '%s points, %s comments' % (meta.get('points', 0), meta.get('num_comments', 0))
            item = build_item(source=source, title=title, summary=summary, url=record.get('url'), url_page='https://news.ycombinator.com/item?id=%s' % meta.get('object_id', ''), published_at=meta.get('created_at'), author=meta.get('author'), native={'score': meta.get('points'), 'score_kind': 'hn_points', 'hn_id': meta.get('object_id'), 'comments': meta.get('num_comments')}, category_hint='industry')
            if item:
                result.items.append(item)
        if not result.items:
            result.warnings.append(f'Hacker News 没有命中「{query}」')
        return result
    params = {'query': query, 'tags': 'story', 'hitsPerPage': max(1, min(50, limit))}
    url = f'https://hn.algolia.com/api/v1/search_by_date?{urlencode(params)}'
    resp = fetch_cached(url, ttl_seconds=1800)
    result.requests += 1
    if resp.status != 200:
        result.error = resp.error or f'HTTP {resp.status}'
        return result
    data = _json_or_none(resp)
    if not isinstance(data, dict):
        result.error = 'Hacker News 返回非 JSON'
        return result
    cutoff = now_utc() - timedelta(days=max(1, days))
    for hit in data.get('hits', []):
        parsed = parse_datetime(hit.get('created_at'))
        if parsed and parsed < cutoff:
            continue
        item_url = hit.get('url') or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        story_text = clean_text(hit.get('story_text'), 400)
        summary = story_text
        if not summary:
            summary = f"{hit.get('points', 0)} points, {hit.get('num_comments', 0)} comments"
        item = build_item(source=source, title=hit.get('title'), summary=summary, url=item_url, url_page=f"https://news.ycombinator.com/item?id={hit.get('objectID')}", published_at=hit.get('created_at'), author=hit.get('author'), native={'score': hit.get('points'), 'score_kind': 'hn_points', 'hn_id': hit.get('objectID'), 'comments': hit.get('num_comments')}, category_hint='industry')
        if item:
            result.items.append(item)
    if not result.items:
        result.warnings.append(f'Hacker News 没有命中「{query}」')
    return result

def fetch_all(terms: Sequence[str], days: int, limit: int, sources: Sequence[str], en_query: Optional[str]=None, feeds: Optional[Sequence[str]]=None, per_source: Optional[int]=None) -> List[SourceResult]:
    results: List[SourceResult] = []
    for source_id in sources:
        adapter = ADAPTERS.get(source_id)
        if adapter is None:
            results.append(SourceResult(source_id, error='未知信源'))
            continue
        started = time.time()
        try:
            result = adapter(terms=terms, days=days, limit=per_source or limit, en_query=en_query, feeds=feeds)
        except Exception as exc:
            result = SourceResult(source_id, error=f'{type(exc).__name__}: {exc}')
        result.elapsed_ms = int((time.time() - started) * 1000)
        results.append(result)
    return results
