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

def _sentence_ledger(markdown: str) -> List[Dict[str, Any]]:
    ledger = []
    for (index, sentence) in enumerate(re.split('(?<=[。！？!?])', markdown), start=1):
        sentence = sentence.strip()
        ids = re.findall('\\[E(\\d+)\\]', sentence)
        if sentence and ids:
            ledger.append({'sentence_id': f's{index}', 'claim': sentence[:240], 'evidence_ids': [f'E{eid}' for eid in ids], 'status': 'supported'})
    return ledger

def _fallback_draft(context: Dict[str, Any], outline: Dict[str, Any], topic: Dict[str, Any]) -> Dict[str, Any]:
    facts = context['facts']
    evidence_map = _evidence_map(context['items'], facts)
    facts_by_evidence = {}
    for fact in facts:
        for eid in fact.get('evidence_ids', []):
            facts_by_evidence.setdefault(eid, fact)
    title = topic.get('title') or outline.get('title') or '未命名'
    lines = [f'# {title}', '']
    lines.append(f"> 证据基础：{len(context['items'])} 条材料，{len(facts)} 条可引用事实。当前为离线骨架稿；数字、引语请打开原文核对，接入模型后可生成完整长稿。")
    lines.append('')
    lines.append('这篇文章不急着先下结论。先把事实、约束和反方证据摆开，再看哪些判断站得住。')
    lines.append('')
    transitions = ['这也是为什么现在值得写：材料已经足够形成判断，但还缺一个把事实串起来的框架。', '事实本身并不复杂，复杂的是它们出现的时间顺序，以及彼此矛盾的地方。', '机制层的关键不是谁对谁错，而是约束条件如何改变了参与方的选择。', '对读者来说，真正有用的不是站队，而是知道哪些结论有证据、哪些还需要观察。', '在证据边界内，可以带走的判断是：先看约束，再看结论。']
    for (index, section) in enumerate(outline.get('sections', [])):
        lines.append(f"## {section.get('heading', '')}")
        lines.append('')
        group = [facts_by_evidence[eid] for eid in section.get('evidence_ids', []) if eid in facts_by_evidence]
        if not group:
            gaps = section.get('key_points') or context['coverage'].get('gaps') or ['证据不足，暂不展开']
            lines.append('> 这一节证据不足：' + '；'.join((str(gap) for gap in gaps[:2])))
            lines.append('')
            continue
        for fact in group[:3]:
            ids = ''.join((f'[{eid}]' for eid in fact.get('evidence_ids', [])))
            lines.append(f"{fact.get('statement', '').rstrip('。')}。{ids}")
            lines.append('')
        lines.append(transitions[min(index, len(transitions) - 1)])
        lines.append('')
    lines.append('## 参考来源')
    lines.append('')
    for (eid, row) in sorted(evidence_map.items(), key=lambda pair: int(pair[0][1:])):
        title_text = row.get('title') or row.get('statement') or eid
        url = row.get('url') or ''
        lines.append(f'- {eid} {title_text}' + (f'：{url}' if url else ''))
    markdown = '\n'.join(lines).strip() + '\n'
    return {'id': 'D1', 'project_id': context['project']['id'], 'outline_id': outline['id'], 'platform': context['project'].get('primary_platform') or 'wechat', 'canonical': True, 'markdown': markdown, 'citations': {eid: row.get('url', '') for (eid, row) in evidence_map.items()}, 'claim_ledger': _sentence_ledger(markdown), 'word_count': len(re.sub('\\s', '', markdown)), 'mode': 'skeleton', 'status': 'draft_ready'}

def _writing_engine(system: str) -> tuple:
    record = knowledge.load_voice_module('writing_engine')
    if not record.get('available'):
        return (system, {'name': 'writing_engine', 'available': False, 'reason': str(record.get('reason') or 'module unavailable')})
    identity = knowledge.voice_identity(record)
    directives = str(record.get('text') or '').strip()
    if directives:
        system += '\n\nApply the loaded My Taste Writing Engine instructions:\n' + directives
    return (system, identity)

def _model_draft(context: Dict[str, Any], outline: Dict[str, Any], topic: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not models.available():
        return None
    system = '你是 Folovo 的成稿编辑。只使用给定证据，逐节写；每个事实句必须带 [E01] 形式的引用。返回 JSON：{"markdown":"...","claim_ledger":[{"sentence_id","claim","evidence_ids","status"}]}。不要写证据里没有的数字、引语或公司。\n' + editorial_policy.rules_for(context['project'], 'draft')
    (system, writing_engine) = _writing_engine(system)
    user = json.dumps({'topic': topic, 'outline': outline, 'facts': context['facts'][:60], 'coverage': context['coverage']}, ensure_ascii=False)
    data = models.call_json(system, user)
    if not data or not data.get('markdown'):
        return None
    markdown = str(data['markdown']).strip() + '\n'
    return {'id': 'D1', 'project_id': context['project']['id'], 'outline_id': outline['id'], 'platform': context['project'].get('primary_platform') or 'wechat', 'canonical': True, 'markdown': markdown, 'citations': {}, 'claim_ledger': data.get('claim_ledger') or _sentence_ledger(markdown), 'word_count': len(re.sub('\\s', '', markdown)), 'mode': 'model', 'writing_engine': writing_engine, 'status': 'draft_ready'}

def _model_platform(context: Dict[str, Any], markdown: str, platform: str) -> tuple:
    if not models.available():
        return (None, None)
    profile = load_profiles().get(platform) or {}
    system = 'You are Folovo\'s platform editor. Adapt the canonical article to the target platform profile. Never change facts, numbers, quotes or key counterevidence. Return JSON: {"markdown": "..."}.\n' + editorial_policy.rules_for(context['project'], 'platform_adapt')
    (system, writing_engine) = _writing_engine(system)
    user = json.dumps({'platform': profile, 'canonical': markdown, 'entities': context.get('entities', []), 'evidence': _evidence_map(context['items'], context['facts'])}, ensure_ascii=False)
    data = models.call_json(system, user)
    return (str((data or {}).get('markdown') or '').strip() or None, writing_engine)

def generate_draft(project_id: str, outline_id: str='O1', platforms: Optional[List[str]]=None, use_model: bool=True) -> Dict[str, Any]:
    context = load_context(project_id)
    project = context['project']
    if project.get('intent') == 'polish':
        outline = read_json(project_id, f'outlines/{outline_id}.json') or {'id': outline_id, 'sections': []}
        topic = {}
        draft = _model_draft(context, outline, topic) if use_model else None
        if not draft:
            seed = project.get('seed') or {}
            article = seed.get('article') or {}
            markdown = article.get('text') or seed.get('text') or ''
            if not markdown.strip():
                raise ValueError("direct polish requires the user's original text")
            draft = {'id': 'D1', 'project_id': project_id, 'outline_id': outline_id, 'platform': project.get('primary_platform') or 'wechat', 'canonical': True, 'markdown': markdown, 'citations': {}, 'claim_ledger': _sentence_ledger(markdown), 'word_count': len(re.sub('\\s', '', markdown)), 'mode': 'polish', 'status': 'draft_ready'}
    else:
        outline = read_json(project_id, f'outlines/{outline_id}.json')
        if not outline:
            raise FileNotFoundError(f'outline not found: {outline_id}')
        projects.require_current_dependency(project, outline, '大纲')
        if outline.get('status') != 'confirmed':
            raise ValueError('大纲尚未确认：folovo confirm-outline <project> <outline_id>')
        topic = next((item for item in context['topics'] if item.get('id') == outline.get('topic_id')), None) or {}
        draft = _model_draft(context, outline, topic) if use_model else None
        if not draft:
            draft = _fallback_draft(context, outline, topic)
    project = context['project']
    _stamp(project, draft)
    selected = platforms or project.get('platforms') or [project.get('primary_platform') or 'wechat']
    evidence_map = _evidence_map(context['items'], context['facts'])
    tags = [entity.get('name', '') for entity in context['entities'][:6]]
    tags.extend(['AI', '科技', '产品', '行业'])
    variants = []
    for platform in selected:
        platform = platform.strip().lower()
        if platform not in load_profiles():
            continue
        (variant_md, writing_engine) = _model_platform(context, draft['markdown'], platform) if use_model else (None, None)
        model_variant = variant_md
        if not variant_md:
            variant_md = adapt_fallback(draft['markdown'], platform, evidence_map, tags)
        variant_id = f"{draft['id']}-{platform}"
        variant = {'id': variant_id, 'platform': platform, 'markdown': variant_md, 'fit': fit(variant_md, platform), 'status': 'generated'}
        if model_variant and writing_engine is not None:
            variant['writing_engine'] = writing_engine
        _stamp(project, variant)
        variants.append(variant)
        write_json(project_id, f'drafts/{variant_id}.json', variant)
        (projects.project_dir(project_id) / 'drafts' / f'{variant_id}.md').write_text(variant_md, encoding='utf-8')
    draft['variants'] = [{'platform': variant['platform'], 'draft_id': variant['id'], 'status': 'generated'} for variant in variants]
    write_json(project_id, f"drafts/{draft['id']}.json", draft)
    (projects.project_dir(project_id) / 'drafts' / f"{draft['id']}.md").write_text(draft['markdown'], encoding='utf-8')
    write_json(project_id, 'platforms.json', {'selected': selected, 'variants': {variant['platform']: variant['id'] for variant in variants}})
    project['status'] = 'draft_ready'
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute('INSERT OR REPLACE INTO content_drafts (project_id, draft_id, outline_id, platform, status, data) VALUES (?, ?, ?, ?, ?, ?)', (project_id, draft['id'], outline_id, draft.get('platform', ''), draft.get('status', ''), json.dumps(draft, ensure_ascii=False)))
        for variant in variants:
            conn.execute('INSERT OR REPLACE INTO content_platform_variants (project_id, draft_id, platform, variant_id, status, data) VALUES (?, ?, ?, ?, ?, ?)', (project_id, draft['id'], variant['platform'], variant['id'], variant['status'], json.dumps(variant, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    words = len(str(draft.get('markdown') or '').split())
    _telemetry.emit('capability.completed', status='completed', product_event='content.draft.generated', task_id=projects.content_task_id(project_id), details={'phase': 'draft', 'record_count': words, 'record_count_bucket': '0' if words <= 0 else '1-9' if words < 10 else '10-99' if words < 100 else '100-999' if words < 1000 else '1000+', 'stage_id': 'draft'})
    return {'draft': draft, 'variants': variants}

def prompt_pack(project_id: str, stage: str, platform: Optional[str]=None) -> Dict[str, Any]:
    context = load_context(project_id)
    topic = next((item for item in context['topics'] if item.get('id') == context['project'].get('selected_topic_id')), None) or {}
    outline = read_json(project_id, 'outlines/O1.json', {})
    writing_engine = None
    if stage == 'seed_analyze':
        system = 'Extract entities, claims, questions and search queries from the seed. Return JSON.'
        user = json.dumps({'seed': context['project'].get('seed'), 'type': context['project'].get('seed_type')}, ensure_ascii=False)
        schema = {'entities': [], 'claims': [], 'questions': [], 'queries': []}
    elif stage == 'topics':
        system = 'Create 3-5 evidence-grounded content topics. Return JSON {topics:[...]}.'
        user = json.dumps({'facts': context['facts'], 'entities': context['entities'], 'coverage': context['coverage']}, ensure_ascii=False)
        schema = {'topics': [{'title': '', 'thesis': '', 'angle': '', 'why_now': '', 'evidence_ids': [], 'gaps': [], 'risk': [], 'score': 0}]}
    elif stage == 'outline':
        system = 'Create a 4-7 section outline from the selected topic and evidence. Return JSON {sections:[...],open_questions:[]}.'
        user = json.dumps({'topic': topic, 'facts': context['facts'], 'coverage': context['coverage']}, ensure_ascii=False)
        schema = {'sections': [{'heading': '', 'purpose': '', 'key_points': [], 'evidence_ids': [], 'word_target': 0}], 'open_questions': []}
    elif stage == 'draft':
        system = 'Write the article section by section from the outline and evidence. Every factual sentence needs [E01]. Return JSON {markdown,claim_ledger}.'
        user = json.dumps({'topic': topic, 'outline': outline, 'facts': context['facts']}, ensure_ascii=False)
        schema = {'markdown': '', 'claim_ledger': [{'sentence_id': '', 'claim': '', 'evidence_ids': [], 'status': 'supported'}]}
    elif stage == 'platform_adapt':
        platform_id = platform or context['project'].get('primary_platform') or 'wechat'
        canonical = read_json(project_id, 'drafts/D1.json', {}).get('markdown', '')
        system = 'Adapt the canonical article to the platform profile. Never change facts, numbers, quotes or counterevidence. Return JSON {markdown}.'
        user = json.dumps({'platform': load_profiles().get(platform_id, {}), 'canonical': canonical, 'entities': context['entities']}, ensure_ascii=False)
        schema = {'markdown': ''}
    else:
        raise ValueError(f'unknown stage: {stage}')
    user_data = json.loads(user)
    (system, user_data, compiled) = editorial_policy.augment_prompt_pack(context['project'], stage, system, user_data)
    if stage in ('draft', 'platform_adapt'):
        (system, writing_engine) = _writing_engine(system)
    product = context['project'].get('product') or {}
    user_data['product'] = product
    user = json.dumps(user_data, ensure_ascii=False)
    pack = {'project_id': project_id, 'stage': stage, 'system': system, 'user': user, 'schema': schema, 'product': product, 'editorial_profile': compiled['profile'], 'host_context_revision': int(context['project'].get('host_context_revision') or 0)}
    if writing_engine is not None:
        pack['writing_engine'] = writing_engine
    if stage in ('draft', 'platform_adapt'):
        prompt_sha256 = 'sha256:' + hashlib.sha256(json.dumps(pack, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        pack['prompt_sha256'] = prompt_sha256
        project = context['project']
        issued = dict(project.get('issued_prompts') or {})
        issued[prompt_sha256] = {'stage': stage, 'platform': platform_id if stage == 'platform_adapt' else '', 'host_context_revision': pack['host_context_revision'], 'writing_engine': writing_engine}
        project['issued_prompts'] = issued
        save_project(project)
    return pack
