from __future__ import annotations
import hashlib
import json
import re
from typing import Any, Dict, List, Optional
from folovo import editorial_policy, knowledge, models, projects, research, routing, store
from folovo import telemetry as _telemetry
from folovo.normalize import clean_text, iso, now_utc
from folovo.platforms import adapt_fallback, fit, load_profiles, title_of
from folovo.projects import load_project, read_json, read_jsonl, save_project, write_json, write_jsonl
from dataclasses import MISSING as _LAZY_DEFAULT

def _apply_response(project_id: str, stage: str, response: Dict[str, Any], writing_engine: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    if stage == 'seed_analyze':
        project = load_project(project_id)
        project.setdefault('seed', {})['entities'] = response.get('entities') or project.get('seed', {}).get('entities', [])
        write_json(project_id, 'seed_analysis.json', response)
        save_project(project)
        return response
    if stage == 'topics':
        gate_info = research.gate(project_id)
        if gate_info['blocked']:
            raise ValueError('证据不足，不能写入选题：' + '；'.join(gate_info['blockers']) + f"。先补证据，或运行 folovo accept-gap {project_id} --note '<原因>'")
        topics = response.get('topics') or []
        if len(topics) < 3:
            raise ValueError('topics response needs at least 3 topics')
        normalized = []
        project = load_project(project_id)
        for (index, topic) in enumerate(topics, start=1):
            topic = dict(topic)
            topic['id'] = f'T{index}'
            topic['project_id'] = project_id
            topic['status'] = topic.get('status', 'proposed')
            _stamp(project, topic)
            normalized.append(topic)
        write_json(project_id, 'topics.json', normalized)
        project['status'] = 'topics_ready'
        save_project(project)
        return {'topics': normalized}
    if stage == 'outline':
        outline = dict(response)
        outline.setdefault('id', 'O1')
        outline['project_id'] = project_id
        outline.setdefault('status', 'proposed')
        project = load_project(project_id)
        _stamp(project, outline)
        write_json(project_id, f"outlines/{outline['id']}.json", outline)
        project['status'] = 'outline_ready'
        save_project(project)
        return outline
    if stage == 'draft':
        if not str(response.get('markdown') or '').strip():
            raise ValueError('draft response needs non-empty markdown')
        context = load_context(project_id)
        outline = read_json(project_id, 'outlines/O1.json', {})
        draft = {'id': 'D1', 'project_id': project_id, 'outline_id': outline.get('id', 'O1'), 'platform': context['project'].get('primary_platform') or 'wechat', 'canonical': True, 'markdown': response.get('markdown', ''), 'citations': {}, 'claim_ledger': response.get('claim_ledger') or _sentence_ledger(response.get('markdown', '')), 'word_count': len(re.sub('\\s', '', response.get('markdown', ''))), 'mode': 'model', 'status': 'draft_ready'}
        if writing_engine is not None:
            draft['writing_engine'] = writing_engine
            draft['writing_prompt_sha256'] = response['prompt_sha256']
        _stamp(context['project'], draft)
        write_json(project_id, f"drafts/{draft['id']}.json", draft)
        (projects.project_dir(project_id) / 'drafts' / f"{draft['id']}.md").write_text(draft['markdown'], encoding='utf-8')
        platforms_list = context['project'].get('platforms') or [context['project'].get('primary_platform') or 'wechat']
        evidence_map = _evidence_map(context['items'], context['facts'])
        tags = [entity.get('name', '') for entity in context['entities'][:6]] + ['AI', '科技', '产品', '行业']
        variants = []
        for platform in platforms_list:
            platform = str(platform).strip().lower()
            if platform not in load_profiles():
                continue
            variant_md = adapt_fallback(draft['markdown'], platform, evidence_map, tags)
            variant = {'id': f"{draft['id']}-{platform}", 'platform': platform, 'markdown': variant_md, 'fit': fit(variant_md, platform), 'status': 'generated'}
            _stamp(context['project'], variant)
            variants.append(variant)
            write_json(project_id, f"drafts/{variant['id']}.json", variant)
            (projects.project_dir(project_id) / 'drafts' / f"{variant['id']}.md").write_text(variant_md, encoding='utf-8')
        draft['variants'] = [{'platform': v['platform'], 'draft_id': v['id'], 'status': 'generated'} for v in variants]
        write_json(project_id, f"drafts/{draft['id']}.json", draft)
        write_json(project_id, 'platforms.json', {'selected': platforms_list, 'variants': {v['platform']: v['id'] for v in variants}})
        project = load_project(project_id)
        project['status'] = 'draft_ready'
        plan = routing.for_project(project)
        completed = {'research': bool(context['items']), 'topics': bool(context['topics']), 'outline': bool(outline)}
        skipped = [name for name in ('research', 'topics', 'outline') if name in (plan.get('optional_stages') or []) and (not completed[name])]
        project['open_path'] = {'mode': 'host_direct', 'skipped_stages': skipped, 'recorded_at': iso(now_utc()), 'boundary': '只跳过当前意图声明为可选且没有已有产出的阶段；质量门与人工批准不变'}
        save_project(project)
        return draft
    if stage == 'platform_adapt':
        platform_id = response.get('platform') or load_project(project_id).get('primary_platform') or 'wechat'
        markdown = str(response.get('markdown') or '').strip()
        if not markdown:
            raise ValueError('platform_adapt response needs markdown')
        variant = {'id': f'D1-{platform_id}', 'platform': platform_id, 'markdown': markdown + '\n', 'fit': fit(markdown, platform_id), 'status': 'generated'}
        if writing_engine is not None:
            variant['writing_engine'] = writing_engine
            variant['writing_prompt_sha256'] = response['prompt_sha256']
        _stamp(load_project(project_id), variant)
        write_json(project_id, f'drafts/D1-{platform_id}.json', variant)
        (projects.project_dir(project_id) / 'drafts' / f'D1-{platform_id}.md').write_text(variant['markdown'], encoding='utf-8')
        return variant
    raise ValueError(f'unknown stage: {stage}')

def _response_writing_engine(project: Dict[str, Any], stage: str, response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if stage not in ('draft', 'platform_adapt'):
        return None
    prompt_sha256 = str(response.get('prompt_sha256') or '')
    claimed = response.get('writing_engine')
    if not prompt_sha256 and claimed is None:
        return None
    issued = (project.get('issued_prompts') or {}).get(prompt_sha256)
    if not isinstance(issued, dict):
        raise ValueError('host response Writing Engine identity has no verified issued prompt binding')
    if issued.get('stage') != stage:
        raise ValueError('host response prompt stage does not match the issued prompt')
    current_revision = int(project.get('host_context_revision') or 0)
    if int(issued.get('host_context_revision') or 0) != current_revision:
        raise ValueError('host response prompt identity belongs to a stale context revision')
    if stage == 'platform_adapt':
        platform_id = response.get('platform') or project.get('primary_platform') or 'wechat'
        if issued.get('platform') != platform_id:
            raise ValueError('host response prompt platform does not match the issued prompt')
    expected = issued.get('writing_engine')
    if claimed != expected:
        raise ValueError('host response writing_engine does not match the issued prompt')
    if not expected or expected.get('available') is False:
        return None
    return expected

def apply_response(project_id: str, stage: str, response: Dict[str, Any], *, provenance: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """Apply a host-generated result and record who produced it.

    The result still goes through the same stage validation and quality gates;
    provenance is an audit record, not an acceptance claim.
    """
    project = load_project(project_id)
    current_revision = int(project.get('host_context_revision') or 0)
    supplied_revision = response.get('host_context_revision', 0)
    try:
        supplied_revision = int(supplied_revision)
    except (TypeError, ValueError):
        raise ValueError('host response host_context_revision must be an integer')
    if supplied_revision != current_revision:
        raise ValueError('host response revision=%s is stale; current host_context_revision=%s' % (supplied_revision, current_revision))
    if stage == 'outline':
        topic_id = response.get('topic_id') or project.get('selected_topic_id')
        topic = next((item for item in read_json(project_id, 'topics.json', []) if item.get('id') == topic_id), None)
        if topic:
            projects.require_current_dependency(project, topic, '选题')
    elif stage == 'draft':
        outline = read_json(project_id, 'outlines/O1.json', {})
        if outline:
            projects.require_current_dependency(project, outline, '大纲')
    elif stage == 'platform_adapt':
        canonical = read_json(project_id, 'drafts/D1.json', {})
        if canonical:
            projects.require_current_dependency(project, canonical, '草稿')
    writing_engine = _response_writing_engine(project, stage, response)
    prepared = dict(response)
    _stamp(project, prepared)
    result = _apply_response(project_id, stage, prepared, writing_engine=writing_engine)
    if provenance:
        project = load_project(project_id)
        digest = 'sha256:' + hashlib.sha256(json.dumps(response, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        project.setdefault('host_submissions', []).append({'stage': stage, 'at': iso(now_utc()), 'host': str(provenance.get('host') or ''), 'model': str(provenance.get('model') or ''), 'session': str(provenance.get('session') or ''), 'payload_sha256': digest})
        save_project(project)
    return result
