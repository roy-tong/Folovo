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

def source_ids() -> List[str]:
    return list(SOURCE_REGISTRY.keys())

def _registry_source(source_id: str) -> Dict[str, Any]:
    row = SOURCE_REGISTRY[source_id]
    return make_source(source_id=row['id'], name=row['name'], kind=row['kind'], lang=row.get('lang', 'mixed'), weight=float(row.get('weight', 1.0)))

def resolve_sources(value: str, days: int=7) -> List[str]:
    raw = (value or 'auto').strip().lower()
    if raw in ('auto', 'all'):
        base = ['aihot', 'radar', 'rss', 'arxiv', 'hn']
        if raw == 'all' or days > 7:
            base.insert(1, 'reports')
        return base
    if raw in ('zh', 'cn', 'chinese'):
        base = ['aihot', 'radar', 'rss']
        if days > 7:
            base.insert(1, 'reports')
        return base
    parts = [part.strip() for part in re.split('[,，\\s]+', raw) if part.strip()]
    return [part for part in parts if part in SOURCE_REGISTRY]

def _json_or_none(resp) -> Optional[Any]:
    try:
        return resp.json()
    except (ValueError, TypeError):
        return None

def _aihot_item(row: Dict[str, Any], source: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    links = row.get('links') or {}
    return build_item(source=source, title=row.get('title'), title_original=row.get('originalTitle'), summary=row.get('summary'), url=links.get('original') or links.get('aihot'), url_page=links.get('aihot'), published_at=row.get('publishedAt'), native={'score': row.get('score'), 'score_kind': 'aihot_score', 'reason': row.get('reason'), 'selected': row.get('selected'), 'native_category': row.get('category'), 'discovered_at': row.get('discoveredAt')}, category_hint=row.get('category', ''))

def _query_variants(term: str) -> List[str]:
    variants = [term]
    compact = re.sub('\\s+', '', term)
    if compact and compact != term:
        variants.append(compact)
    return variants[:2]

def _collect_aihot_items(term: str, window: str, limit: int, source: Dict[str, Any], result: SourceResult, seen: set) -> None:
    params = {'mode': 'all', 'window': window, 'q': term, 'limit': min(100, max(10, limit)), 'by': 'published', 'lang': 'zh'}
    url = f'{AIHOT_BASE}/api/v1/items?{urlencode(params)}'
    resp = fetch_cached(url, ttl_seconds=300)
    result.requests += 1
    if resp.status != 200:
        result.warnings.append(f'AIHOT items「{term}」失败：{resp.error or resp.status}')
        return
    data = _json_or_none(resp)
    if not isinstance(data, dict):
        result.warnings.append(f'AIHOT items「{term}」返回非 JSON')
        return
    for row in data.get('items', []):
        item = _aihot_item(row, source)
        if item and item['id'] not in seen:
            seen.add(item['id'])
            result.items.append(item)
    if resp.stale:
        result.warnings.append('AIHOT items 使用了本地过期缓存。')

def fetch_aihot(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, deep: bool=True, **_: Any) -> SourceResult:
    result = SourceResult('aihot')
    source = _registry_source('aihot')
    window = '24h' if days <= 1 else '7d'
    if days > 7:
        result.warnings.append('AIHOT 条目接口只覆盖 7 天；更长历史请用日报/周报/月报归档。')
    seen: set = set()
    for term in list(terms)[:3]:
        term = term.strip()
        if len(term) < 2:
            continue
        for variant in _query_variants(term):
            _collect_aihot_items(variant, window, limit, source, result, seen)
    hot_resp = fetch_cached(f'{AIHOT_BASE}/api/v1/hot-topics', ttl_seconds=300)
    result.requests += 1
    hot_matches: List[Dict[str, Any]] = []
    if hot_resp.status == 200:
        hot_data = _json_or_none(hot_resp)
        if isinstance(hot_data, dict):
            for row in hot_data.get('items', [])[:10]:
                if any((term_match(row.get('title', ''), term) for term in terms)):
                    hot_matches.append(row)
    else:
        result.warnings.append(f'AIHOT hot-topics 失败：{hot_resp.error or hot_resp.status}')
    story_budget = 2 if deep else 0
    for row in hot_matches[:4]:
        links = row.get('links') or {}
        story_id = row.get('storyPublicId')
        source_count = row.get('sourceCount')
        participant_count = row.get('participantCount')
        summary = f'多源共同报道：{source_count} 家独立来源，{participant_count} 个参与方。' if source_count else ''
        item = build_item(source=source, title=row.get('title'), summary=summary, url=links.get('original') or links.get('aihot'), url_page=links.get('story') or links.get('aihot'), published_at=row.get('latestAt'), native={'score': None, 'score_kind': 'aihot_hot', 'story_id': story_id, 'source_count': source_count, 'signal_count': row.get('signalCount'), 'participant_count': participant_count}, category_hint='industry')
        if not item:
            continue
        if story_id and story_budget > 0:
            story_resp = fetch_cached(f'{AIHOT_BASE}/api/v1/stories/{quote(str(story_id))}', ttl_seconds=600)
            result.requests += 1
            story_budget -= 1
            story_data = _json_or_none(story_resp) if story_resp.status == 200 else None
            if isinstance(story_data, dict):
                story = story_data.get('story') or {}
                digest = clean_text(story.get('digest'), 900)
                if digest:
                    item['summary'] = digest
                item['native']['story_digest'] = digest or None
                item['native']['report_count'] = story.get('reportCount')
        if item['id'] not in seen:
            seen.add(item['id'])
            result.items.append(item)
    return result

def fetch_aihot_reports(terms: Sequence[str], days: int, limit: int, en_query: Optional[str]=None, **_: Any) -> SourceResult:
    result = SourceResult('reports')
    source = _registry_source('reports')
    max_days = min(60, max(1, days))
    if days > 60:
        result.warnings.append('AIHOT 日报回补单次最多 60 期；更长历史请分段运行。')
    list_resp = fetch_cached(f'{AIHOT_BASE}/api/v1/dailies?limit={max_days}', ttl_seconds=3600)
    result.requests += 1
    if list_resp.status != 200:
        result.error = f'日报索引失败：{list_resp.error or list_resp.status}'
        return result
    data = _json_or_none(list_resp)
    entries = (data or {}).get('items', [])[:max_days] if isinstance(data, dict) else []
    for entry in entries:
        date = entry.get('date')
        if not date:
            continue
        report_resp = fetch_cached(f'{AIHOT_BASE}/api/v1/dailies/{quote(str(date))}', ttl_seconds=86400)
        result.requests += 1
        if report_resp.status != 200:
            result.warnings.append(f'日报 {date} 失败：{report_resp.error or report_resp.status}')
            continue
        payload = _json_or_none(report_resp)
        report = (payload or {}).get('report', {}) if isinstance(payload, dict) else {}
        if not report:
            continue
        rows: List[Dict[str, Any]] = []
        lead = report.get('lead') or {}
        if lead.get('title'):
            rows.append({'title': lead.get('title'), 'summary': lead.get('leadParagraph') or '', 'links': report.get('links') or {}, 'publishedAt': report.get('windowEnd') or date, '_section': '头条'})
        for section in report.get('sections', []):
            label = section.get('label') or ''
            for row in section.get('items', []):
                row = dict(row)
                row['_section'] = label
                rows.append(row)
        for row in report.get('flashes', []):
            row = dict(row)
            row['_section'] = '快讯'
            rows.append(row)
        for row in report.get('highlights', []):
            row = dict(row)
            row['_section'] = '亮点'
            rows.append(row)
        for row in rows:
            blob = str(row.get('title') or '') + ' ' + str(row.get('summary') or '')
            if not any((term_match(blob, term) for term in terms)):
                continue
            links = row.get('links') or {}
            item = build_item(source=source, title=row.get('title'), summary=row.get('summary') or '', url=links.get('original') or links.get('aihot') or report.get('links', {}).get('aihot'), url_page=links.get('aihot') or report.get('links', {}).get('aihot'), published_at=row.get('publishedAt') or report.get('windowEnd') or date, native={'score': None, 'score_kind': 'aihot_report', 'report_date': date, 'section': row.get('_section')}, tags=[row.get('_section') or ''])
            if item:
                result.items.append(item)
        if len(result.items) >= limit:
            break
    return result

def _radar_row(row: Dict[str, Any], source: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = row.get('title') or row.get('title_zh') or row.get('title_en') or row.get('title_original')
    summary = row.get('summary') or row.get('description') or ''
    if not summary:
        bits = []
        if row.get('ai_label'):
            bits.append(f"标签：{row['ai_label']}")
        if row.get('source_tier_label'):
            bits.append(f"信源层级：{row['source_tier_label']}")
        summary = '；'.join(bits)
    return build_item(source=source, title=title, title_original=row.get('title_original') or row.get('title_en'), summary=summary, url=row.get('url') or row.get('primary_url'), url_page=row.get('primary_url') or row.get('url'), published_at=row.get('published_at') or row.get('first_seen_at'), native={'score': row.get('ai_score'), 'score_kind': 'radar_ai_score', 'ai_label': row.get('ai_label'), 'source_tier': row.get('source_tier'), 'site_id': row.get('site_id'), 'site_name': row.get('site_name'), 'story_id': row.get('story_id')}, category_hint=row.get('ai_label', ''), tags=[row.get('ai_label'), row.get('source_tier_label')])
