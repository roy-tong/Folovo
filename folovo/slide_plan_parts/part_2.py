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

def build_brief(project_id: str, draft_id: str='D1', theme: str='', platform: str='', tier: str='') -> Dict[str, Any]:
    project = load_project(project_id)
    theme = design_mod.resolve_default_theme(project, requested=theme)
    draft = read_json(project_id, f'drafts/{draft_id}.json', {})
    if not draft:
        raise FileNotFoundError(f'draft not found: {draft_id}')
    projects.require_current_dependency(project, draft, '草稿')
    if draft.get('status') != 'approved':
        raise ValueError('草稿尚未批准；先 review 再 approve')
    platform = (platform or draft.get('platform') or project.get('primary_platform') or 'wechat').strip()
    variant = _approved_platform_variant(project_id, draft, platform)
    variant_state = 'base'
    if variant is not None:
        draft = variant
        variant_state = str(variant.get('id') or platform)
    review = _review_for(project_id, str(draft.get('id') or draft_id))
    projects.require_current_approval(project, draft, review)
    markdown = str(draft.get('markdown') or '')
    outline_id = str(draft.get('outline_id') or 'O1')
    outline = read_json(project_id, f'outlines/{outline_id}.json', {})
    if not outline:
        raise FileNotFoundError(f'outline not found: {outline_id}')
    topic = _topic_for(project, outline)
    coverage = read_json(project_id, 'coverage.json', {}) or {}
    items = read_jsonl(project_id, 'items.jsonl')
    facts = read_jsonl(project_id, 'facts.jsonl')
    fact_rows = _fact_rows(project_id, topic, outline)
    if not fact_rows:
        raise ValueError('证据账本没有可用事实；先 research，不能用一个空事实页代替')
    explicit_tier = str(tier or '').strip()
    plan_tier = str(routing.for_project(project).get('deck_tier') or DRAFT_TIER)
    requested_tier = normalize_tier(explicit_tier or plan_tier)
    tier_from_plan = not explicit_tier
    tier_state = requested_tier
    direction: Dict[str, Any] = {}
    creative_unavailable = ''
    if requested_tier == 'creative':
        direction = creative_direction()
        if not direction.get('available'):
            tier_state = 'professional'
            creative_unavailable = str(direction.get('reason') or '')
    platform_name = _platform_name(platform)
    title = clean_text(project.get('title') or topic.get('title') or '内容演示', 100)
    fact_statements = {clean_text(fact.get('statement'), 160) for fact in facts}
    claim = clean_text(topic.get('thesis') or '', 160)
    if claim in fact_statements:
        claim = ''
    thesis = claim or f"基于 {len(items)} 条证据 / {int(coverage.get('independent_sources') or 0)} 个独立来源的论证；结论与下一步见正文。"
    closing_statement = claim or title
    verdict = str(review.get('verdict') or 'UNREVIEWED')
    verdict_short = {'PASS': '复核通过', 'PASS_WITH_GAP': '复核通过，有未覆盖缺口', 'FAIL': '复核未通过', 'UNREVIEWED': '未复核'}.get(verdict, verdict)
    evidence_count = len(items)
    fact_count = len(facts)
    independent = int(coverage.get('independent_sources') or 0)
    word_count = int(draft.get('word_count') or len(re.sub('\\s', '', markdown)))
    variants = _variant_count(project_id, draft)
    gaps = [str(item) for item in coverage.get('gaps') or [] if str(item).strip()]
    today = iso(now_utc())[:10]
    hero = {'component': 'brand.hero-statement', 'data': {'eyebrow': 'FOLOVO / 内容演示', 'statement': title, 'lede': thesis, 'proof_points': [{'value': str(evidence_count), 'label': '条证据'}, {'value': str(independent), 'label': '个独立来源'}, {'value': str(word_count), 'label': '字成稿'}], 'brand': 'FOLOVO / DECK', 'meta': [platform_name, today, verdict_short], 'source': f'来源：Folovo 材料账本；{evidence_count} 条材料 / {independent} 个独立来源', 'motif': 'rings'}, 'notes': '开场只讲一句：这篇稿子基于哪些证据，结论是什么。不要补页面上没有的数字。'}
    boundary = editorial_policy.closing_boundary_slide(project, fact_rows, gaps, _gap_text(project, coverage))
    steps = _outline_steps(outline)

    def _step_weight(step: Dict[str, Any]) -> int:
        return len([item for item in str(step.get('output') or '').split(' · ') if item and item != '待补'])
    active_step = max(steps, key=_step_weight)['no'] if steps else ''
    structure = {'component': 'workflow.animated-flow', 'data': {'eyebrow': '文章怎么展开', 'title': '文章按五步展开，每步都有依据', 'lede': '按已确认大纲展开；没有材料的段落退回补料。', 'steps': steps, 'output_label': '本节证据', 'variant': 'focus', 'active_step': active_step, 'note_left': f'大纲 {outline_id} · {len(steps)} 节', 'note_right': f'复核：{verdict_short}', 'source': '来源：Folovo 已确认大纲与材料账本'}, 'notes': '按节讲文章怎么展开；某节没有来源编号时，明确说这是待补项。'}
    deliverables = {'component': 'product.business-bento', 'data': {'eyebrow': '交付内容', 'title': '一份成稿，四种交付方式', 'lede': '同一套事实，按用途拆开；不改变数字和引语。', 'variant': 'hero', 'items': [{'label': '成稿', 'value': f'{word_count} 字', 'desc': '已批准的平台成稿；引用与证据附录随稿导出。', 'span': 'wide', 'accent': True}, {'label': '平台变体', 'value': f'{variants} 个', 'desc': '同一事实下的结构、长度和语气变体；每个变体独立复核。', 'span': 'normal', 'accent': False}, {'label': '证据附录', 'value': f'{evidence_count} 条', 'desc': f'{fact_count} 条事实；来源、引语和口径保留。', 'span': 'normal', 'accent': False}, {'label': '演示稿', 'value': '5 页', 'desc': 'My Taste 组件渲染的静态 HTML；可打印 PDF，暂不导出 PPTX。', 'span': 'wide', 'accent': False}], 'source': '来源：Folovo 导出清单；平台变体数量来自项目草稿'}, 'notes': '说明每种交付物能做什么、不能做什么；PPTX 尚未实现，不要承诺。'}
    closing = {'component': 'brand.hero-statement', 'data': {'eyebrow': '结论', 'statement': closing_statement, 'lede': '把结论落到一个可执行的下一步。', 'proof_points': [{'value': str(word_count), 'label': '字成稿'}, {'value': str(variants), 'label': '个平台变体'}, {'value': str(len(outline.get('sections') or [])), 'label': '个章节'}], 'brand': 'FOLOVO / DECK', 'meta': [platform_name, today], 'source': '来源：Folovo 已批准稿与大纲；本页不新增事实', 'motif': 'line'}, 'notes': '收束到结论和下一步；证据边界放到最后一页，不在正文重复。'}
    slides: List[Dict[str, Any]] = [hero, structure, deliverables, closing, boundary]
    if tier_state != DRAFT_TIER:
        body = [hero, _agenda_page(outline, outline_id, verdict_short), structure]
        body.extend(_section_pages(project_id, outline))
        body.extend([deliverables, closing])
        appendix = _appendix_page(project_id, topic, outline, shown=len(fact_rows))
        if appendix is not None:
            body.append(appendix)
        body.append(boundary)
        slides = body
    deliverables['data']['items'][3]['value'] = f'{len(slides)} 页'
    creative_block: Dict[str, Any] = {'requested': requested_tier, 'requested_from_plan': tier_from_plan, 'mode': tier_state, 'design_tier': tier_state, 'concept': '一条从证据到成稿的论证线', 'motif': 'evidence-line', 'note': TIER_NOTES[tier_state]}
    if creative_unavailable:
        creative_block['creative_unavailable'] = creative_unavailable
    if tier_state == 'creative':
        plan = creative_mod.build_plan(home=str(direction.get('home') or ''), module=direction.get('module') or {}, business_goal=project.get('title') or title, audience=project.get('audience') or '', facts=facts, gaps=gaps, slides=slides, outline=outline, closing_statement=closing_statement)
        creative_block['design_system'] = direction.get('design_system') or {}
        creative_block['acceptance'] = list(CREATIVE_ACCEPTANCE)
        creative_block['review'] = {'status': 'pending_human_signoff', 'criteria': list(CREATIVE_ACCEPTANCE)}
        creative_block['status'] = 'awaiting_host_design'
        creative_block['module'] = direction.get('module') or {}
        creative_block['instructions'] = direction.get('instructions') or ''
        creative_block['plan'] = plan
        creative_block['pending'] = list(plan.get('pending') or [])
        slides = []
    material = {'goal': project.get('title') or title, 'audience': project.get('audience') or '', 'platform': platform, 'draft': markdown, 'outline': outline, 'facts': facts, 'evidence': items, 'coverage': coverage}
    return {'schema': BRIEF_SCHEMA, 'id': f'folovo-{project_id}-{draft_id}', 'title': title, 'subtitle': claim or '证据、限制与下一步', 'theme': theme, 'brand': 'FOLOVO / DECK', 'audience': clean_text(project.get('audience') or '', 60), 'date': today, 'source_note': 'Folovo 证据稿 · 发布前复核', 'platform': platform, 'creative': creative_block, 'editorial': editorial_policy.directives_for(project, stage='deck', kind='deck'), 'material': material, 'source': {'project_id': project_id, 'draft_id': draft_id, 'outline_id': outline_id, 'topic_id': topic.get('id') or '', 'review_verdict': verdict, 'draft_sha256': review.get('content_sha256') or review_mod.content_sha256(markdown), 'platform_variant': variant_state, 'evidence_count': evidence_count, 'fact_count': fact_count, 'independent_sources': independent, 'gaps': gaps}, 'slides': slides}

def _section_pages(project_id: str, outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    """逐节论证页：每节一页，本节证据原样带出来，没证据就说没证据。"""
    pages: List[Dict[str, Any]] = []
    sections = [item for item in outline.get('sections') or [] if isinstance(item, dict)][:6]
    for (index, section) in enumerate(sections, start=1):
        heading = clean_text(section.get('heading') or f'第 {index} 节', 40)
        purpose = clean_text(section.get('purpose') or '', 90) or '本节按大纲展开。'
        evidence_ids = {str(item) for item in section.get('evidence_ids') or []}
        rows = _rows_from_facts(project_id, evidence_ids, limit=3, strict=True) if evidence_ids else []
        for point in (section.get('key_points') or [])[:max(0, 3 - len(rows))]:
            text = clean_text(point, 140)
            if text:
                rows.append({'id': '—', 'claim': text, 'source': '待补', 'date': '', 'status': 'unverified'})
        if not rows:
            rows = [{'id': '—', 'claim': '本节内容待补。', 'source': '待补', 'date': '', 'status': 'unverified'}]
        pages.append({'component': 'evidence.fact-grid', 'data': {'eyebrow': f'第 {index} 节', 'title': heading, 'lede': purpose, 'facts': rows, 'variant': 'lead', 'source': '来源：Folovo 材料账本与已确认大纲'}, 'notes': '先讲本节主张，再给出证据编号；待补项留到最后一页统一说明。'})
    return pages

def _agenda_page(outline: Dict[str, Any], outline_id: str, verdict_short: str) -> Dict[str, Any]:
    milestones = []
    for (index, section) in enumerate([item for item in outline.get('sections') or [] if isinstance(item, dict)][:6], start=1):
        evidence = [str(item) for item in section.get('evidence_ids') or []]
        milestones.append({'phase': f'{index:02d}', 'name': clean_text(section.get('heading') or f'第 {index} 节', 40), 'desc': clean_text(section.get('purpose') or '本节按大纲展开。', 80), 'evidence': '本节证据：' + ' · '.join(evidence) if evidence else '待补', 'now': index == 1})
    return {'component': 'roadmap.milestone-story', 'data': {'eyebrow': '阅读顺序', 'title': '接下来按这条线展开', 'lede': '按确认的大纲展开，不新增事实。', 'milestones': milestones, 'source': f'来源：Folovo 已确认大纲 {outline_id}', 'focus': f'复核：{verdict_short}；证据边界在最后一页。'}, 'notes': '这页只报议程和节次，不新增事实；讲完直接进正文论证。'}
