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

def load_context(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    return {'project': project, 'items': read_jsonl(project_id, 'items.jsonl'), 'facts': read_jsonl(project_id, 'facts.jsonl'), 'entities': read_json(project_id, 'entities.json', []), 'coverage': read_json(project_id, 'coverage.json', {}), 'topics': read_json(project_id, 'topics.json', [])}

def _stamp(project: Dict[str, Any], artifact: Dict[str, Any]) -> Dict[str, Any]:
    artifact['host_context_revision'] = int(project.get('host_context_revision') or 0)
    return artifact

def _evidence_map(items: List[Dict[str, Any]], facts: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    mapping: Dict[str, Dict[str, Any]] = {}
    for item in items:
        eid = item.get('evidence_id')
        if eid:
            mapping[eid] = {'title': item.get('title', ''), 'url': item.get('url') or item.get('url_page') or '', 'summary': item.get('summary', ''), 'statement': ''}
    for fact in facts:
        for eid in fact.get('evidence_ids', []):
            if eid not in mapping:
                mapping[eid] = {'title': fact.get('source_title', ''), 'url': fact.get('source_url', ''), 'summary': '', 'statement': ''}
            mapping[eid]['statement'] = fact.get('statement', '')
    return mapping

def _topic_score(evidence_ids: List[str], coverage: Dict[str, Any]) -> int:
    score = 55 + min(30, len(evidence_ids) * 5)
    if not coverage.get('gaps'):
        score += 10
    if coverage.get('official_sources', 0) > 0:
        score += 5
    return min(95, score)

def _fallback_topics(context: Dict[str, Any], count: int=5) -> List[Dict[str, Any]]:
    project = context['project']
    items = context['items']
    facts = context['facts']
    entities = context['entities']
    coverage = context['coverage']
    seed = project.get('seed') or {}
    title = project.get('title') or seed.get('text') or '这个选题'
    entity = entities[0]['name'] if entities else ''
    evidence_pool = []
    for fact in facts:
        for eid in fact.get('evidence_ids', []):
            if eid and eid not in evidence_pool:
                evidence_pool.append(eid)
    if not evidence_pool:
        evidence_pool = [item.get('evidence_id') for item in items if item.get('evidence_id')]
    seed_text = clean_text(seed.get('text') or '', 120)
    non_seed_facts = [fact for fact in facts if fact.get('source_id') != 'seed']
    signal_facts = [fact for fact in non_seed_facts if re.search('\\d|发布|宣布|超过|达到|增长|下降|融资|收购|定价|上线', fact.get('statement', ''))]
    top_fact = next((fact['statement'] for fact in signal_facts if len(fact.get('statement', '')) >= 20), next((fact['statement'] for fact in non_seed_facts if len(fact.get('statement', '')) >= 24), facts[0]['statement'] if facts else items[0].get('summary', '') if items else ''))
    gaps = coverage.get('gaps', [])
    candidates = [{'title': f'{title}：从 {len(items)} 条证据看，真正值得写的是什么', 'thesis': top_fact or f'{title} 的关键不在表面事件，而在背后的机制。', 'angle': '事件/证据复盘', 'why_now': '已有足够材料，但多数报道停留在事实层'}, {'title': f'{entity or title}的机会与风险：三个容易被忽略的信号', 'thesis': f'{entity or title} 的公开叙事与证据之间存在落差。', 'angle': '机会/风险对照', 'why_now': '近期有新增事实，适合做阶段性判断'}, {'title': f'数字背后的 {entity or title}：关键事实与边界', 'thesis': '把数字放回上下文，结论会比标题更保守。', 'angle': '数据/证据核对', 'why_now': '数字传播快，但口径和边界常被忽略'}, {'title': f'反方：{entity or title} 最容易被忽略的风险', 'thesis': '主流叙事只讲收益，反方证据没有被充分讨论。', 'angle': '反方/风险', 'why_now': '风险信号已经出现，但还没进入主流讨论'}, {'title': f'时间线：{title} 过去 30 天发生了什么', 'thesis': '把事件放回时间线，才能看出转折点。', 'angle': '时间线/复盘', 'why_now': '多个节点已经发生，适合做一次整理'}]
    topics: List[Dict[str, Any]] = []
    for (index, candidate) in enumerate(candidates[:max(3, count)], start=1):
        ids = evidence_pool[:min(5, len(evidence_pool))] or [f'E{index:02d}']
        topics.append({'id': f'T{index}', 'project_id': project['id'], 'title': clean_text(candidate['title'], 120), 'thesis': clean_text(candidate['thesis'], 240), 'angle': candidate['angle'], 'audience': project.get('audience') or 'AI 从业者与科技读者', 'why_now': candidate['why_now'], 'evidence_ids': ids, 'gaps': gaps[:3], 'risk': ['部分事实仍需原文核对'] if gaps else [], 'score': _topic_score(ids, coverage), 'status': 'proposed'})
    return topics

def _model_topics(context: Dict[str, Any], count: int) -> Optional[List[Dict[str, Any]]]:
    if not models.available():
        return None
    system = '你是 Folovo 的选题编辑。只根据给定证据提出选题，不要引入外部事实。返回 JSON：{"topics":[{"title","thesis","angle","why_now","evidence_ids","gaps","risk","score"}]}。每个选题至少引用 2 个 evidence_ids；没有证据的角度不要提。\n' + editorial_policy.rules_for(context['project'], 'topics')
    user = json.dumps({'seed': context['project'].get('seed'), 'facts': context['facts'][:40], 'entities': context['entities'], 'coverage': context['coverage'], 'count': count}, ensure_ascii=False)
    data = models.call_json(system, user)
    topics = (data or {}).get('topics')
    if not isinstance(topics, list) or len(topics) < 3:
        return None
    result = []
    for (index, topic) in enumerate(topics[:count], start=1):
        if not isinstance(topic, dict) or not topic.get('title'):
            continue
        result.append({'id': f'T{index}', 'project_id': context['project']['id'], 'title': clean_text(topic.get('title'), 120), 'thesis': clean_text(topic.get('thesis'), 240), 'angle': clean_text(topic.get('angle'), 80), 'audience': context['project'].get('audience') or 'AI 从业者与科技读者', 'why_now': clean_text(topic.get('why_now'), 120), 'evidence_ids': topic.get('evidence_ids') or [], 'gaps': topic.get('gaps') or [], 'risk': topic.get('risk') or [], 'score': int(topic.get('score') or 70), 'status': 'proposed'})
    return result if len(result) >= 3 else None

def generate_topics(project_id: str, count: int=5, use_model: bool=True) -> List[Dict[str, Any]]:
    context = load_context(project_id)
    if not context['items']:
        raise ValueError('没有证据；先运行 folovo research ' + project_id)
    gate_info = research.gate(project_id)
    if gate_info['blocked']:
        raise ValueError('证据不足，不能生成选题：' + '；'.join(gate_info['blockers']) + f"。先补证据，或运行 folovo accept-gap {project_id} --note '<原因>'")
    topics = _model_topics(context, count) if use_model else None
    if not topics:
        topics = _fallback_topics(context, count)
    project = context['project']
    for topic in topics:
        _stamp(project, topic)
    write_json(project_id, 'topics.json', topics)
    project['status'] = 'topics_ready'
    save_project(project)
    conn = store.connect(None)
    try:
        for topic in topics:
            conn.execute('INSERT OR REPLACE INTO content_topics (project_id, topic_id, title, status, score, data) VALUES (?, ?, ?, ?, ?, ?)', (project_id, topic['id'], topic['title'], topic.get('status', ''), topic.get('score', 0), json.dumps(topic, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    _telemetry.emit('capability.completed', status='completed', product_event='content.topic.generated', task_id=projects.content_task_id(project_id), details={'phase': 'topics', 'topic_count': len(topics), 'stage_id': 'topics'})
    return topics

def select_topic(project_id: str, topic_id: str) -> Dict[str, Any]:
    topics = read_json(project_id, 'topics.json', [])
    selected = next((topic for topic in topics if topic.get('id') == topic_id), None)
    if not selected:
        raise ValueError(f'topic not found: {topic_id}')
    projects.require_current_dependency(load_project(project_id), selected, '选题')
    for topic in topics:
        topic['status'] = 'selected' if topic.get('id') == topic_id else 'proposed'
    write_json(project_id, 'topics.json', topics)
    project = load_project(project_id)
    project['selected_topic_id'] = topic_id
    project['status'] = 'topic_selected'
    save_project(project)
    _telemetry.emit('capability.completed', status='completed', product_event='content.topic.selected', task_id=projects.content_task_id(project_id), details={'phase': 'topic', 'stage_id': 'topic_selection'})
    return selected

def _fallback_outline(context: Dict[str, Any], topic: Dict[str, Any], sections: int=5) -> Dict[str, Any]:
    facts = context['facts']
    coverage = context['coverage']
    evidence_ids = topic.get('evidence_ids') or [fact['evidence_ids'][0] for fact in facts[:5] if fact.get('evidence_ids')]
    facts_by_evidence = {}
    for fact in facts:
        for eid in fact.get('evidence_ids', []):
            facts_by_evidence.setdefault(eid, fact)
    selected_facts = [facts_by_evidence[eid] for eid in evidence_ids if eid in facts_by_evidence]
    selected_facts = [fact for fact in selected_facts if fact.get('source_id') != 'seed'] + [fact for fact in selected_facts if fact.get('source_id') == 'seed']
    if not selected_facts:
        selected_facts = [fact for fact in facts if fact.get('source_id') != 'seed'] + [fact for fact in facts if fact.get('source_id') == 'seed']
    length = int((context['project'].get('constraints') or {}).get('length') or 3000)
    targets = max(300, length // max(3, sections))
    headings = editorial_policy.outline_headings(context['project'])
    outline_sections = []
    for (index, (heading, purpose)) in enumerate(headings[:sections]):
        start = index * 2
        group = selected_facts[start:start + 3] or selected_facts[:2]
        ids = []
        for fact in group:
            for eid in fact.get('evidence_ids', []):
                if eid and eid not in ids:
                    ids.append(eid)
        ids = ids[:4]
        key_points = []
        for fact in group:
            statement = fact.get('statement', '')[:80]
            if statement and statement not in key_points:
                key_points.append(statement)
        key_points = key_points[:3]
        if not key_points:
            key_points = [f'补充证据：{gap}' for gap in coverage.get('gaps', [])[:2]]
        outline_sections.append({'heading': heading, 'purpose': purpose, 'key_points': key_points, 'evidence_ids': ids, 'word_target': targets})
    return {'id': 'O1', 'project_id': context['project']['id'], 'topic_id': topic['id'], 'title': topic['title'], 'sections': outline_sections, 'open_questions': coverage.get('gaps', [])[:5], 'status': 'proposed'}

def _model_outline(context: Dict[str, Any], topic: Dict[str, Any], sections: int) -> Optional[Dict[str, Any]]:
    if not models.available():
        return None
    system = '你是 Folovo 的大纲编辑。只使用给定证据，输出 JSON：{"sections":[{"heading","purpose","key_points","evidence_ids","word_target"}],"open_questions":[]}。' + editorial_policy.outline_instruction(context['project']) + '\n' + editorial_policy.rules_for(context['project'], 'outline')
    user = json.dumps({'topic': topic, 'facts': context['facts'][:50], 'coverage': context['coverage'], 'sections': sections}, ensure_ascii=False)
    data = models.call_json(system, user)
    sections_data = (data or {}).get('sections')
    if not isinstance(sections_data, list) or len(sections_data) < 3:
        return None
    return {'id': 'O1', 'project_id': context['project']['id'], 'topic_id': topic['id'], 'title': topic['title'], 'sections': sections_data[:7], 'open_questions': (data or {}).get('open_questions') or [], 'status': 'proposed'}

def generate_outline(project_id: str, topic_id: Optional[str]=None, sections: int=5, use_model: bool=True) -> Dict[str, Any]:
    context = load_context(project_id)
    topic_id = topic_id or context['project'].get('selected_topic_id')
    topic = next((item for item in context['topics'] if item.get('id') == topic_id), None)
    if not topic:
        raise ValueError('请先选择选题：folovo select-topic <project> <topic_id>')
    projects.require_current_dependency(context['project'], topic, '选题')
    outline = _model_outline(context, topic, sections) if use_model else None
    if not outline:
        outline = _fallback_outline(context, topic, sections)
    project = context['project']
    _stamp(project, outline)
    write_json(project_id, f"outlines/{outline['id']}.json", outline)
    project['status'] = 'outline_ready'
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute('INSERT OR REPLACE INTO content_outlines (project_id, outline_id, topic_id, status, data) VALUES (?, ?, ?, ?, ?)', (project_id, outline['id'], topic['id'], outline.get('status', ''), json.dumps(outline, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    _telemetry.emit('capability.completed', status='completed', product_event='content.outline.generated', task_id=projects.content_task_id(project_id), details={'phase': 'outline', 'page_count': len(outline.get('sections') or []), 'stage_id': 'outline'})
    return outline

def confirm_outline(project_id: str, outline_id: str='O1') -> Dict[str, Any]:
    outline = read_json(project_id, f'outlines/{outline_id}.json')
    if not outline:
        raise FileNotFoundError(f'outline not found: {outline_id}')
    projects.require_current_dependency(load_project(project_id), outline, '大纲')
    outline['status'] = 'confirmed'
    write_json(project_id, f'outlines/{outline_id}.json', outline)
    project = load_project(project_id)
    project['status'] = 'outline_confirmed'
    save_project(project)
    _telemetry.emit('capability.completed', status='completed', product_event='content.outline.confirmed', task_id=projects.content_task_id(project_id), details={'phase': 'outline', 'stage_id': 'outline_confirmation'})
    return outline
