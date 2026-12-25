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

def _appendix_page(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any], shown: int) -> Optional[Dict[str, Any]]:
    rows = _rows_from_facts(project_id, _preferred_ids(topic, outline), limit=40)
    rest = rows[shown:]
    if not rest:
        return None
    return {'component': 'evidence.fact-grid', 'data': {'eyebrow': '附录', 'title': '其余材料与来源', 'lede': '正文没引用的证据不丢；回答提问时从这里取。', 'facts': rest[:12], 'variant': 'compact', 'source': '来源：Folovo 材料账本附录；编号与日期保留'}, 'notes': '附录不逐条讲，只说明「还有这些」；被追问时再翻。'}

def _slot_texts(slide: Dict[str, Any]) -> List[tuple]:
    data = slide.get('data') or {}
    rows: List[tuple] = []
    for key in ('title', 'statement'):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            rows.append(('title', value))
    for key in ('lede', 'subtitle'):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            rows.append(('lede', value))
    for key in ('facts', 'items', 'steps', 'milestones', 'proof_points'):
        for row in data.get(key) or []:
            if not isinstance(row, dict):
                continue
            for field in ('claim', 'desc', 'label', 'name', 'text'):
                value = row.get(field)
                if isinstance(value, str) and value.strip():
                    rows.append(('desc' if field != 'claim' else 'claim', value))
    notes = slide.get('notes')
    if isinstance(notes, str) and notes.strip():
        rows.append(('notes', notes))
    return rows

def audit_brief(brief: Dict[str, Any]) -> Dict[str, Any]:
    """Check a deck brief for density and layout variety before rendering.

    This is advisory, not a gate: it catches the two failures that make a
    static deck feel either empty or unreadable. The renderer still owns the
    final visual decision.
    """
    slides = [slide for slide in brief.get('slides') or [] if isinstance(slide, dict)]
    issues: List[Dict[str, Any]] = []
    previous = ''
    run = 0
    for (index, slide) in enumerate(slides, start=1):
        component = str(slide.get('component') or '')
        data = slide.get('data') or {}
        title = clean_text(data.get('title') or data.get('statement') or component, 48)
        counts = {'evidence.fact-grid': len([item for item in data.get('facts') or [] if isinstance(item, dict)]), 'workflow.animated-flow': len([item for item in data.get('steps') or [] if isinstance(item, dict)]), 'product.business-bento': len([item for item in data.get('items') or [] if isinstance(item, dict)]), 'roadmap.milestone-story': len([item for item in data.get('milestones') or [] if isinstance(item, dict)]), 'brand.hero-statement': len([item for item in data.get('proof_points') or [] if isinstance(item, dict)])}
        count = counts.get(component)
        limits = {'evidence.fact-grid': (2, 6), 'workflow.animated-flow': (3, 6), 'product.business-bento': (2, 4), 'roadmap.milestone-story': (3, 6), 'brand.hero-statement': (0, 3)}
        if count is not None and component in limits:
            (low, high) = limits[component]
            if count < low:
                issues.append({'slide': index, 'kind': 'sparse', 'component': component, 'title': title, 'count': count, 'detail': f'{component} 只有 {count} 个内容单元，页面可能过空'})
            elif count > high:
                issues.append({'slide': index, 'kind': 'dense', 'component': component, 'title': title, 'count': count, 'detail': f'{component} 有 {count} 个内容单元，超过建议上限 {high}'})
        if not str(slide.get('notes') or '').strip():
            issues.append({'slide': index, 'kind': 'missing-notes', 'component': component, 'title': title, 'detail': '缺少演讲备注，现场容易照读页面'})
        for (slot, text) in _slot_texts(slide):
            length = len(re.sub('\\s', '', text))
            budget = SLOT_BUDGET.get(slot, 60)
            if length > budget:
                issues.append({'slide': index, 'kind': 'slot_over_budget', 'component': component, 'title': title, 'slot': slot, 'chars': length, 'budget': budget, 'detail': '%s 槽位 %d 字，超过 %d 字预算；先删内容或拆页，不要缩字号' % (slot, length, budget)})
        if component and component == previous:
            run += 1
        else:
            previous = component
            run = 1
        if run == 3:
            issues.append({'slide': index, 'kind': 'repetition', 'component': component, 'title': title, 'count': run, 'detail': f'连续 3 页使用同一组件 {component}，建议插入图表、对比或分隔页'})
    return {'issues': issues, 'count': len(issues), 'ok': not issues}

def _brief_slide_title(slide: Dict[str, Any]) -> str:
    data = slide.get('data') or {}
    return clean_text(data.get('title') or data.get('statement') or '', 120)

def _brief_visible_text(slide: Dict[str, Any]) -> str:
    """What a reader must read: title, lede/claim, gap and item labels."""
    mod = knowledge._load('deck_plan')
    if mod is not None:
        return mod.component_visible_text(slide.get('data') or {})
    return _brief_slide_title(slide)

def _brief_text_chars(slide: Dict[str, Any]) -> int:
    return len(re.sub('\\s', '', _brief_visible_text(slide)))

def _brief_role(index: int, total: int, component: str, eyebrow: str) -> str:
    composition = f'{component} {eyebrow}'.lower()
    if index == 1:
        return 'cover'
    if 'agenda' in composition or '议程' in eyebrow:
        return 'agenda'
    if 'appendix' in composition or '附录' in eyebrow:
        return 'appendix'
    if index == total:
        return 'decision'
    if 'fact-grid' in composition or composition.startswith('evidence'):
        return 'evidence'
    if 'chart' in composition or 'metric' in composition:
        return 'chart'
    return 'argument'

def _brief_spine(brief: Dict[str, Any], pages: List[Any]) -> List[Dict[str, Any]]:
    """Rebuild the argument spine from the confirmed outline, without inventing it."""
    outline = (brief.get('material') or {}).get('outline') or {}
    sections = [row for row in outline.get('sections') or [] if isinstance(row, dict)][:6]
    if not sections:
        return []
    numbered: Dict[int, List[int]] = {}
    indexes: List[int] = []
    for page in pages:
        idx = int(page['index'] if isinstance(page, dict) else page.index)
        eyebrow = str((page.get('section') if isinstance(page, dict) else page.section) or '')
        indexes.append(idx)
        for number in range(1, len(sections) + 1):
            if eyebrow.startswith('第 %d 节' % number) or eyebrow.startswith('论证 %02d' % number):
                numbered.setdefault(number, []).append(idx)
    if not numbered:
        return []
    first = min((min(rows) for rows in numbered.values()))
    last = max((max(rows) for rows in numbered.values()))
    fallback = clean_text(brief.get('subtitle') or brief.get('title') or '', 200)
    spine: List[Dict[str, Any]] = []
    opening = [idx for idx in indexes if idx < first]
    if opening and first <= len(indexes):
        spine.append({'section': '开场', 'takeaway': fallback, 'pages': opening})
    for (number, section) in enumerate(sections, start=1):
        rows = numbered.get(number) or []
        if not rows:
            continue
        spine.append({'section': clean_text(section.get('heading') or '第 %d 节' % number, 60), 'takeaway': clean_text(section.get('purpose') or section.get('heading') or fallback, 200), 'pages': rows})
    closing = [idx for idx in indexes if idx > last]
    if closing and last:
        spine.append({'section': '收尾', 'takeaway': fallback, 'pages': closing})
    return spine

def _require_deck_plan():
    mod = knowledge._load('deck_plan')
    if mod is None:
        raise RuntimeError('缺少共享页面合同模块（ovo_content.deck_plan）')
    return mod

def plan_from_brief(brief: Dict[str, Any], response: Optional[Dict[str, Any]]=None, slides: Optional[List[Dict[str, Any]]]=None, *, compile_boxes: bool=True):
    """Convert a component brief or host-authored creative deck into ``ovo.deck-plan/1``."""
    deck_plan = _require_deck_plan()
    contract = (response or {}).get('deck') or {}
    canvas = contract.get('canvas') or {'width': 1600, 'height': 900}
    pages = []
    if slides is not None:
        measured = {int(row['index']): row for row in contract.get('measurements') or [] if isinstance(row, dict) and str(row.get('index') or '').isdigit()}
        total = len(slides)
        for (index, slide) in enumerate(slides, start=1):
            default_role = 'cover' if index == 1 else 'decision' if index == total else 'argument'
            is_boundary = slide.get('boundary') is True
            role = 'appendix' if is_boundary else deck_plan._normalize_role(str(slide.get('role') or ''), default_role)
            meas = {key: slide[key] for key in _SLIDE_MEASUREMENT_KEYS if slide.get(key) not in (None, '', [], {})}
            if index in measured:
                meas.update(measured[index])
            pages.append(deck_plan.DeckPage(index=index, label=str(slide.get('label') or ''), role=role, title=clean_text(slide.get('title') or '', 120), claim=str(slide.get('claim') or ''), section=str(slide.get('section') or ''), notes=str(slide.get('notes') or ''), theme=str(slide.get('theme') or ''), track=str(slide.get('track') or ''), boundary=is_boundary, covers=list(slide.get('covers') or []), metrics=list(slide.get('metrics') or []), kind='custom_html', component=str(slide.get('mode') or 'Custom'), html=str(slide.get('html') or ''), css=str(slide.get('css') or ''), items=slide.get('items'), claim_items=slide.get('claim_items'), has_visual=slide.get('has_visual'), measurements=meas or None))
    else:
        brief_slides = [slide for slide in brief.get('slides') or [] if isinstance(slide, dict)]
        total = len(brief_slides)
        for (index, slide) in enumerate(brief_slides, start=1):
            data = slide.get('data') or {}
            eyebrow = str(data.get('eyebrow') or '')
            component = str(slide.get('component') or '')
            title = _brief_slide_title(slide)
            is_boundary = '证据边界' in eyebrow or '证据边界' in title
            role = 'appendix' if is_boundary else _brief_role(index, total, component, eyebrow)
            fact_rows = [row for row in data.get('facts') or [] if isinstance(row, dict)]
            covers = list(dict.fromkeys((str(row.get('id')) for row in fact_rows if str(row.get('id') or '') not in ('', '—'))))[:12]
            boxes = deck_plan.compile_component_boxes(component, data, index=index, total=total, canvas=canvas) if compile_boxes else []
            pages.append(deck_plan.DeckPage(index=index, label=str(index), role=role, title=title, claim=clean_text(data.get('lede') or data.get('statement') or '', 200), section=eyebrow, notes=str(slide.get('notes') or ''), theme=str(slide.get('theme') or ''), track=str(slide.get('track') or ''), boundary=is_boundary, covers=covers, metrics=_metrics_from_rows(fact_rows), kind='component', boxes=boxes, component=component, data=dict(data)))
    spine = list(contract.get('spine') or [])
    if response is None and (not spine):
        spine = _brief_spine(brief, pages)
    return deck_plan.DeckPlan(schema=deck_plan.SCHEMA, deck_id=clean_text(brief.get('id') or '', 120), title=clean_text(brief.get('title') or '', 160), subtitle=clean_text(brief.get('subtitle') or '', 200), mode='creative' if slides is not None else 'brief', tier=str((brief.get('creative') or {}).get('design_tier') or DRAFT_TIER), theme=str(brief.get('theme') or design_mod.DEFAULT_EDITORIAL_THEME), canvas=canvas, pages=pages, spine=spine, anchors=list(contract.get('anchors') or []), type_scale=dict(contract.get('type_scale') or {}), narrative=contract.get('narrative') if isinstance(contract.get('narrative'), dict) else None)

def build_review_document(brief: Dict[str, Any], response: Optional[Dict[str, Any]]=None, slides: Optional[List[Dict[str, Any]]]=None) -> Dict[str, Any]:
    """Turn a deck brief or a host creative submission into ``ovo.deck-review/1``."""
    deck_plan = _require_deck_plan()
    return deck_plan.to_review_document(plan_from_brief(brief, response=response, slides=slides))

def _apply_measurements(pages: List[Dict[str, Any]], measurements: Any) -> None:
    """Merge browser measurements (``window.__deckLayout``) into review pages."""
    _require_deck_plan().apply_measurements_to_pages(pages, measurements)
