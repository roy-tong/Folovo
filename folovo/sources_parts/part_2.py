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

def fetch_radar(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, **_: Any) -> SourceResult:
    result = SourceResult('radar')
    source = _registry_source('radar')
    cutoff = now_utc() - timedelta(days=max(1, days))
    data: Optional[Dict[str, Any]] = None
    for (path, ttl) in (('archive.json', 6 * 3600), ('latest-24h-all.json', 900), ('daily-brief.json', 900)):
        resp = fetch_cached(f'{RADAR_BASE}/{path}', ttl_seconds=ttl)
        result.requests += 1
        if resp.status == 200:
            payload = _json_or_none(resp)
            if isinstance(payload, dict):
                data = payload
                if path != 'archive.json':
                    result.warnings.append(f'radar 归档不可用，降级到 {path}。')
                break
        result.warnings.append(f'radar {path} 失败：{resp.error or resp.status}')
    if not data:
        result.error = 'AI News Radar 数据不可用'
        return result
    rows = data.get('items') or data.get('items_all') or []
    for row in rows:
        published = row.get('published_at') or row.get('first_seen_at')
        parsed = parse_datetime(published)
        if parsed and parsed < cutoff:
            continue
        blob = ' '.join((str(row.get(key) or '') for key in ('title', 'title_zh', 'title_en', 'title_original', 'summary', 'description')))
        if not any((term_match(blob, term) for term in terms)):
            continue
        item = _radar_row(row, source)
        if item:
            result.items.append(item)
        if len(result.items) >= limit:
            break
    return result

def _feed_entries(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{'title': row.get('title', ''), 'link': row.get('link') or row.get('url', ''), 'summary': row.get('summary', ''), 'published': row.get('published') or row.get('published_at') or row.get('updated', ''), 'author': row.get('author', ''), 'categories': row.get('categories', [])} for row in rows]

def _stdlib_feed(text: str) -> List[Dict[str, Any]]:

    def local(tag):
        return str(tag).rsplit('}', 1)[-1].lower()

    def value(node, names):
        for child in list(node):
            if local(child.tag) in names:
                return ''.join(child.itertext()).strip() or str(child.get('href') or '')
        return ''
    try:
        root = ET.fromstring(text)
        nodes = [node for node in root.iter() if local(node.tag) in ('item', 'entry')]
    except ET.ParseError:
        return []
    return _feed_entries([{'title': value(node, ('title',)), 'url': value(node, ('link', 'guid', 'id')), 'summary': value(node, ('description', 'summary', 'content')), 'published': value(node, ('pubdate', 'published', 'updated', 'date')), 'author': value(node, ('author', 'creator'))} for node in nodes])

def parse_feed(text: str) -> List[Dict[str, Any]]:
    from folovo import knowledge
    shared = knowledge.shared_acquisition()
    if shared is not None and callable(getattr(shared, 'parse_feed', None)):
        try:
            return _feed_entries(shared.parse_feed(text)['items'])
        except (ValueError, TypeError):
            return []
    try:
        import feedparser
        parsed = feedparser.parse(text)
        return _feed_entries(list(getattr(parsed, 'entries', None) or []))
    except (ImportError, ValueError, TypeError):
        return _stdlib_feed(text)

def _shared_feed(feed: Dict[str, Any]):
    from folovo import knowledge
    shared = knowledge.shared_acquisition()
    if shared is None or not callable(getattr(shared, 'fetch_rss', None)):
        return None

    def opener(_request, timeout):
        response = fetch_cached(feed['url'], ttl_seconds=1800, timeout=timeout)
        if response.status != 200:
            raise ValueError('feed HTTP %s: %s' % (response.status, response.error or 'failed'))
        return _CachedHTTPResponse(response)
    return shared.fetch_rss(feed['url'], access_basis='registered public RSS/Atom feed', source=feed['id'], opener=opener)

def _shared_hn(query: str, limit: int):
    from folovo import knowledge
    shared = knowledge.shared_acquisition()
    if shared is None or not callable(getattr(shared, 'fetch_hn_search', None)):
        return None

    def opener(request, timeout):
        response = fetch_cached(request.full_url, ttl_seconds=1800, timeout=timeout)
        if response.status != 200:
            raise ValueError('HN HTTP %s: %s' % (response.status, response.error or 'failed'))
        return _CachedHTTPResponse(response)
    return shared.fetch_hn_search(query, limit=limit, sort_by_date=True, opener=opener)

def _feed_source(feed: Dict[str, Any]) -> Dict[str, Any]:
    return make_source(source_id=f"rss:{feed['id']}", name=feed['name'], kind='rss', lang=feed.get('lang', 'mixed'), weight=float(feed.get('weight', 1.0)))

def fetch_rss(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, feeds: Optional[Sequence[str]]=None, **_: Any) -> SourceResult:
    result = SourceResult('rss')
    feed_list: List[Dict[str, Any]] = []
    for (index, item) in enumerate(feeds or [], start=1):
        if isinstance(item, dict):
            url = str(item.get('url') or '').strip()
            if not url:
                continue
            feed_list.append({'id': str(item.get('id') or f'custom-{index}'), 'name': str(item.get('name') or url), 'url': url, 'lang': str(item.get('lang') or 'mixed'), 'weight': float(item.get('weight', 0.95) or 0.95)})
        else:
            url = str(item).strip()
            if not url:
                continue
            host = urlsplit(url).netloc.lower() or f'feed-{index}'
            feed_list.append({'id': f'custom-{index}', 'name': f'自定义：{host}', 'url': url, 'lang': 'mixed', 'weight': 0.95})
    feed_list.extend(FEEDS)
    cutoff = now_utc() - timedelta(days=max(1, days))
    for feed in feed_list:
        result.requests += 1
        try:
            acquired = _shared_feed(feed)
            if acquired is not None:
                entries = _feed_entries(acquired['metadata']['items'])
            else:
                resp = fetch_cached(feed['url'], ttl_seconds=1800)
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
            blob = ' '.join((str(entry.get(key) or '') for key in ('title', 'summary')))
            if not any((term_match(blob, term) for term in terms)):
                continue
            parsed = parse_datetime(entry.get('published'))
            if parsed and parsed < cutoff:
                continue
            item = build_item(source=source, title=entry.get('title'), summary=entry.get('summary'), url=entry.get('link'), published_at=entry.get('published'), author=entry.get('author'), tags=entry.get('categories', []), native={'score': None, 'score_kind': 'rss'})
            if item:
                result.items.append(item)
                matched += 1
        if matched == 0:
            result.warnings.append(f"{feed['name']} 近 {days} 天没有命中关键词")
    return result

def fetch_arxiv(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, **_: Any) -> SourceResult:
    result = SourceResult('arxiv')
    source = _registry_source('arxiv')
    query = (en_query or ' '.join(terms)).strip()
    if not query or CJK_RE.search(query):
        result.warnings.append('arXiv 跳过：中文关键词请用 --en 提供英文别名。')
        return result
    params = {'search_query': f'all:"{query}"', 'start': 0, 'max_results': max(1, min(50, limit)), 'sortBy': 'submittedDate', 'sortOrder': 'descending'}
    url = f'https://export.arxiv.org/api/query?{urlencode(params)}'
    resp = fetch_cached(url, ttl_seconds=3600)
    result.requests += 1
    if resp.status != 200:
        result.error = resp.error or f'HTTP {resp.status}'
        return result
    entries = parse_feed(resp.text())
    cutoff = now_utc() - timedelta(days=max(1, days))
    for entry in entries:
        parsed = parse_datetime(entry.get('published'))
        if parsed and parsed < cutoff:
            continue
        item = build_item(source=source, title=entry.get('title'), summary=entry.get('summary'), url=entry.get('link'), published_at=entry.get('published'), author=entry.get('author'), tags=entry.get('categories', []), native={'score': None, 'score_kind': 'arxiv'}, category_hint='paper')
        if item:
            result.items.append(item)
    if not result.items:
        result.warnings.append(f'arXiv 没有命中「{query}」')
    return result
