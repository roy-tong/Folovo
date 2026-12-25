from __future__ import annotations
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional
from folovo import creative as creative_mod
from folovo import design as design_mod
from folovo import editorial_policy, knowledge, platforms, projects, review as review_mod, routing
from folovo.normalize import clean_text, iso, now_utc
from folovo.projects import load_project, project_dir, read_json, read_jsonl
from dataclasses import MISSING as _LAZY_DEFAULT

def normalize_tier(value: str) -> str:
    """把用户写的档位收敛到三档；认不出的一律按结构草稿处理。"""
    text = str(value or '').strip().lower()
    if text in ('creative', 'creative-direction', '创意', '创意版'):
        return 'creative'
    if text in ('professional', 'pro', '专业', '专业版'):
        return 'professional'
    return DRAFT_TIER

def design_system(home: str) -> Dict[str, Any]:
    """My Taste 的设计令牌身份：哪个版本、什么名字、在哪。"""
    if not home:
        return {}
    tokens_file = Path(home) / 'design' / 'tokens.json'
    try:
        data = json.loads(tokens_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {'name': str(data.get('name') or ''), 'tokens_version': str(data.get('version') or ''), 'path': str(tokens_file)}

def _discover_direction() -> Dict[str, Any]:
    record = knowledge.load_voice_module('creative_direction')
    home = str(record.get('home') or '')
    if not record.get('available'):
        reason = str(record.get('reason') or '找到 My Taste，但没有 creative_direction 模块')
        return {'available': False, 'home': home, 'reason': 'My Taste Creative Direction 不可用：' + reason}
    return {'available': True, 'home': home, 'design_system': design_system(home), 'module': knowledge.voice_identity(record), 'instructions': str(record.get('text') or '')}

def creative_direction() -> Dict[str, Any]:
    """My Taste Creative Direction 是否真的可调用。

    能力发现不等于接入：模块缺失或共享层不可用时如实返回 unavailable，
    由调用方降到专业版并写明原因，不静默假装创意版。每次发现都记一条能力
    使用记录，否则「创意版从来没真正接上」这件事只在当次输出里存在。
    """
    body = _discover_direction()
    from folovo import capability_log
    capability_log.record('creative_direction', status='ok' if body.get('available') else 'fallback', fallback='' if body.get('available') else str(body.get('reason') or ''), detail=str(body.get('home') or ''), once_key='creative:%s:%s' % ('ok' if body.get('available') else 'fallback', body.get('reason') or body.get('home') or ''))
    return body

def document_renderer() -> Dict[str, Any]:
    record = knowledge.load_voice_module('document_renderer')
    if not record.get('available'):
        return record
    if not record.get('executables'):
        return dict(record, available=False, text='', reason='My Taste document_renderer declares no executable')
    return record

def mytaste_home() -> Optional[Path]:
    record = knowledge.load_voice_module('document_renderer')
    home = record.get('home')
    return Path(home) if record.get('available') and home else None

def _approved_platform_variant(project_id: str, draft: Dict[str, Any], platform: str) -> Optional[Dict[str, Any]]:
    """Return the addressed variant; the shared validator rejects stale approval."""
    for item in draft.get('variants') or []:
        if not isinstance(item, dict):
            continue
        if str(item.get('platform') or '') != platform:
            continue
        variant_id = str(item.get('draft_id') or item.get('id') or '')
        if not variant_id:
            continue
        variant = read_json(project_id, f'drafts/{variant_id}.json', {})
        if variant and str(variant.get('platform') or '') == platform:
            return variant
    return None

def renderer_identity(record: Dict[str, Any], executable: Optional[Dict[str, Any]]=None) -> Dict[str, str]:
    identity = knowledge.voice_identity(record)
    executable = executable or (identity.get('executables') or [{}])[0]
    return {'name': 'document_renderer', 'home': identity['home'], 'manifest_version': identity['manifest_version'], 'module_version': identity['module_version'], 'version': identity['module_version'] or 'unknown', 'entry': identity['entry'], 'manifest_sha256': identity['manifest_sha256'], 'entry_sha256': identity['entry_sha256'], 'executable': str(executable.get('path') or ''), 'executable_sha256': str(executable.get('sha256') or ''), 'fingerprint': str(executable.get('sha256') or ''), 'compatibility': 'unknown'}

def _platform_name(platform: str) -> str:
    profiles = platforms.load_profiles()
    profile = profiles.get(platform) or {}
    return str(profile.get('name') or platform or '未指定平台')

def _review_for(project_id: str, draft_id: str) -> Dict[str, Any]:
    specific = read_json(project_id, f'reviews/{draft_id}.json', {}) if draft_id else {}
    if specific:
        return specific
    return read_json(project_id, 'reviews/R1.json', {})

def _topic_for(project: Dict[str, Any], outline: Dict[str, Any]) -> Dict[str, Any]:
    topics = read_json(project['id'], 'topics.json', [])
    selected = project.get('selected_topic_id') or outline.get('topic_id')
    for topic in topics:
        if topic.get('id') == selected:
            return topic
    return {}

def _preferred_ids(topic: Dict[str, Any], outline: Dict[str, Any]) -> set:
    preferred = set(topic.get('evidence_ids') or [])
    for section in outline.get('sections') or []:
        preferred.update(section.get('evidence_ids') or [])
    return preferred

def _rows_from_facts(project_id: str, preferred: set, limit: int=4, strict: bool=False) -> List[Dict[str, Any]]:
    """把事实账本折成演示用行；``strict`` 只要命中所选证据的事实。"""
    items = {str(item.get('evidence_id')): item for item in read_jsonl(project_id, 'items.jsonl') if item.get('evidence_id')}
    facts = [fact for fact in read_jsonl(project_id, 'facts.jsonl') if isinstance(fact, dict)]

    def score(fact: Dict[str, Any]) -> tuple:
        ids = set(fact.get('evidence_ids') or [])
        return (1 if ids & preferred else 0, 1 if fact.get('status') == 'supported' else 0, len(ids))
    rows: List[Dict[str, Any]] = []
    seen = set()
    for fact in sorted(facts, key=score, reverse=True):
        statement = clean_text(fact.get('statement'), 140)
        if not statement or statement in seen:
            continue
        if strict and (not set(fact.get('evidence_ids') or []) & preferred):
            continue
        seen.add(statement)
        evidence_ids = [str(item) for item in fact.get('evidence_ids') or []]
        evidence_id = evidence_ids[0] if evidence_ids else str(fact.get('fact_id') or 'F?')
        item = items.get(evidence_id) or {}
        source = fact.get('source_title') or ((item.get('source') or {}).get('name') or '')
        status = str(fact.get('status') or 'unverified')
        if status not in ('supported', 'partial', 'unverified'):
            status = 'unverified'
        rows.append({'id': evidence_id, 'claim': statement, 'source': clean_text(source, 48) or '来源未标', 'date': str(item.get('published_at') or fact.get('published_at') or '')[:10], 'status': status})
        for (key, limit) in (('metric', 40), ('value', 24), ('unit', 12), ('scope', 80), ('entity', 60)):
            value = fact.get(key)
            if value in (None, ''):
                continue
            rows[-1][key] = value if not isinstance(value, str) else clean_text(value, limit)
        if len(rows) >= limit:
            break
    return rows

def _fact_rows(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any], limit: int=4) -> List[Dict[str, Any]]:
    return _rows_from_facts(project_id, _preferred_ids(topic, outline), limit)

def _metrics_from_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Facts that carry a value also carry what the number measures.

    A deck page may only show a prominent number when the ledger can say what
    it counts, over which population/period, and where it came from; otherwise
    the reader is left asking "5,000万次 of what?".
    """
    metrics: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get('value') in (None, ''):
            continue
        metrics.append({'value': str(row.get('value')), 'unit': str(row.get('unit') or ''), 'label': clean_text(row.get('metric') or row.get('claim') or '', 40), 'scope': clean_text(row.get('scope') or row.get('entity') or '', 80), 'source': clean_text(row.get('source') or '', 120)})
    return metrics

def _gap_text(project: Dict[str, Any], coverage: Dict[str, Any]) -> str:
    gaps = [str(item) for item in coverage.get('gaps') or [] if str(item).strip()]
    accepted = (project.get('accepted_gaps') or {}).get('gaps') or []
    if gaps:
        text = '；'.join(gaps[:3])
        if accepted:
            text += '（已接受，原因见项目记录）'
        return text
    return '未记录覆盖缺口；完整清单见证据附录。'

def _outline_steps(outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    sections = [item for item in outline.get('sections') or [] if isinstance(item, dict)][:5]
    steps = []
    for (index, section) in enumerate(sections, start=1):
        heading = clean_text(section.get('heading') or f'第 {index} 节', 40)
        purpose = clean_text(section.get('purpose') or '', 90)
        points = '；'.join((str(item) for item in (section.get('key_points') or [])[:2]))
        desc = purpose or '本节按大纲展开。'
        detail = clean_text(points, 70)
        evidence = [str(item) for item in section.get('evidence_ids') or []]
        steps.append({'no': f'{index:02d}', 'title': heading, 'desc': desc, 'detail': detail, 'output': ' · '.join(evidence) if evidence else '待补'})
    return steps

def _variant_count(project_id: str, draft: Dict[str, Any]) -> int:
    variants = draft.get('variants') or []
    if variants:
        return len(variants)
    return len(list(project_dir(project_id).glob(f"drafts/{draft.get('id', 'D1')}-*.json")))
