from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import platforms, projects, review as review_mod
from .normalize import clean_text, iso, now_utc
from .projects import load_project, project_dir, read_json, read_jsonl

DECK_SCHEMA = "folovo.deck/1"
BRIEF_SCHEMA = "my-voice.deck-brief/1"


def myvoice_home() -> Optional[Path]:
    """Locate the My Voice skill that owns the presentation renderer.

    Folovo does not vendor the design system. The renderer is an optional local
    adapter: when it is absent, Folovo still writes a valid deck brief and says
    so instead of pretending to have produced a deck.
    """
    env = os.environ.get("FOLOVO_MYVOICE_HOME")
    if env:
        path = Path(env).expanduser()
        return path if (path / "registry" / "render_deck.py").exists() else None
    candidates = [
        Path(__file__).resolve().parents[4] / "05-工具中心" / "skills" / "my-voice",
        Path.home() / "Documents" / "AI 工作台" / "05-工具中心" / "skills" / "my-voice",
        Path.home() / ".agents" / "skills" / "my-voice",
    ]
    for path in candidates:
        if (path / "registry" / "render_deck.py").exists():
            return path
    return None


def _platform_name(platform: str) -> str:
    profiles = platforms.load_profiles()
    profile = profiles.get(platform) or {}
    return str(profile.get("name") or platform or "未指定平台")


def _review_for(project_id: str, draft_id: str) -> Dict[str, Any]:
    review = read_json(project_id, "reviews/R1.json", {})
    if not review:
        review = read_json(project_id, f"reviews/{draft_id}.json", {})
    return review if isinstance(review, dict) else {}


def _topic_for(project: Dict[str, Any], outline: Dict[str, Any]) -> Dict[str, Any]:
    topics = read_json(project["id"], "topics.json", [])
    selected = project.get("selected_topic_id") or outline.get("topic_id")
    for topic in topics:
        if topic.get("id") == selected:
            return topic
    return {}


def _fact_rows(project_id: str, topic: Dict[str, Any], outline: Dict[str, Any], limit: int = 4) -> List[Dict[str, Any]]:
    items = {
        str(item.get("evidence_id")): item
        for item in read_jsonl(project_id, "items.jsonl")
        if item.get("evidence_id")
    }
    facts = [fact for fact in read_jsonl(project_id, "facts.jsonl") if isinstance(fact, dict)]
    preferred = set(topic.get("evidence_ids") or [])
    for section in outline.get("sections") or []:
        preferred.update(section.get("evidence_ids") or [])

    def score(fact: Dict[str, Any]) -> tuple:
        ids = set(fact.get("evidence_ids") or [])
        return (
            1 if ids & preferred else 0,
            1 if fact.get("status") == "supported" else 0,
            len(ids),
        )

    rows: List[Dict[str, Any]] = []
    seen = set()
    for fact in sorted(facts, key=score, reverse=True):
        statement = clean_text(fact.get("statement"), 140)
        if not statement or statement in seen:
            continue
        seen.add(statement)
        evidence_ids = [str(item) for item in fact.get("evidence_ids") or []]
        evidence_id = evidence_ids[0] if evidence_ids else str(fact.get("fact_id") or "F?")
        item = items.get(evidence_id) or {}
        source = fact.get("source_title") or ((item.get("source") or {}).get("name") or "")
        status = str(fact.get("status") or "unverified")
        if status not in ("supported", "partial", "unverified"):
            status = "unverified"
        rows.append(
            {
                "id": evidence_id,
                "claim": statement,
                "source": clean_text(source, 48) or "来源未标",
                "date": str(item.get("published_at") or fact.get("published_at") or "")[:10],
                "status": status,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _gap_text(project: Dict[str, Any], coverage: Dict[str, Any]) -> str:
    gaps = [str(item) for item in coverage.get("gaps") or [] if str(item).strip()]
    accepted = (project.get("accepted_gaps") or {}).get("gaps") or []
    if gaps:
        text = "；".join(gaps[:3])
        if accepted:
            text += "（已接受，原因见项目记录）"
        return text
    return "未记录覆盖缺口；这不等于没有缺口，发布前仍需人工复核。"


def _outline_steps(outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    sections = [item for item in outline.get("sections") or [] if isinstance(item, dict)][:5]
    steps = []
    for index, section in enumerate(sections, start=1):
        heading = clean_text(section.get("heading") or f"第 {index} 节", 40)
        purpose = clean_text(section.get("purpose") or "", 90)
        points = "；".join(str(item) for item in (section.get("key_points") or [])[:2])
        desc = purpose or "本节按大纲展开。"
        detail = clean_text(points, 70)
        evidence = [str(item) for item in section.get("evidence_ids") or []]
        steps.append(
            {
                "no": f"{index:02d}",
                "title": heading,
                "desc": desc,
                "detail": detail,
                "output": " · ".join(evidence) if evidence else "未标证据",
            }
        )
    return steps


def _variant_count(project_id: str, draft: Dict[str, Any]) -> int:
    variants = draft.get("variants") or []
    if variants:
        return len(variants)
    return len(list(project_dir(project_id).glob(f"drafts/{draft.get('id', 'D1')}-*.json")))


def build_brief(
    project_id: str,
    draft_id: str = "D1",
    theme: str = "executive-editorial",
    platform: str = "",
) -> Dict[str, Any]:
    project = load_project(project_id)
    draft = read_json(project_id, f"drafts/{draft_id}.json", {})
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    if draft.get("status") != "approved":
        raise ValueError("草稿尚未批准；先 review 再 approve")
    review = _review_for(project_id, draft_id)
    markdown = str(draft.get("markdown") or "")
    if review.get("content_sha256") and review["content_sha256"] != review_mod.content_sha256(markdown):
        raise ValueError("草稿在批准后被修改；先重新 review 和 approve")

    outline_id = str(draft.get("outline_id") or "O1")
    outline = read_json(project_id, f"outlines/{outline_id}.json", {})
    if not outline:
        raise FileNotFoundError(f"outline not found: {outline_id}")
    topic = _topic_for(project, outline)
    coverage = read_json(project_id, "coverage.json", {}) or {}
    items = read_jsonl(project_id, "items.jsonl")
    facts = read_jsonl(project_id, "facts.jsonl")
    fact_rows = _fact_rows(project_id, topic, outline)
    if not fact_rows:
        raise ValueError("证据账本没有可用事实；先 research，不能用一个空事实页代替")

    platform = (platform or draft.get("platform") or project.get("primary_platform") or "wechat").strip()
    platform_name = _platform_name(platform)
    title = clean_text(project.get("title") or topic.get("title") or "内容演示", 100)
    fact_statements = {clean_text(fact.get("statement"), 160) for fact in facts}
    claim = clean_text(topic.get("thesis") or "", 160)
    if claim in fact_statements:
        claim = ""
    thesis = claim or f"基于 {len(items)} 条证据 / {int(coverage.get('independent_sources') or 0)} 个独立来源的内容演示；结论与缺口见稿。"
    closing_statement = claim or title
    verdict = str(review.get("verdict") or "UNREVIEWED")
    verdict_short = verdict.replace("PASS_WITH_GAP", "PASS*")
    evidence_count = len(items)
    fact_count = len(facts)
    independent = int(coverage.get("independent_sources") or 0)
    word_count = int(draft.get("word_count") or len(re.sub(r"\s", "", markdown)))
    variants = _variant_count(project_id, draft)
    gaps = [str(item) for item in coverage.get("gaps") or [] if str(item).strip()]
    today = iso(now_utc())[:10]

    hero = {
        "component": "brand.hero-statement",
        "data": {
            "eyebrow": "FOLOVO / EVIDENCE TO DECK",
            "statement": title,
            "lede": thesis,
            "proof_points": [
                {"value": str(evidence_count), "label": "条证据"},
                {"value": str(independent), "label": "个独立来源"},
                {"value": str(word_count), "label": "字成稿"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today, verdict_short],
            "source": f"来源：Folovo 证据账本；{evidence_count} 条证据 / {independent} 个独立来源",
            "motif": "rings",
        },
        "notes": "开场只讲一句：这篇稿子基于哪些证据，结论是什么。不要补页面上没有的数字。",
    }
    evidence = {
        "component": "evidence.fact-grid",
        "data": {
            "eyebrow": "证据 / EVIDENCE",
            "title": "支撑判断的事实，与仍未覆盖的缺口",
            "lede": "每条事实保留证据编号、来源和原文；缺口不补记忆。",
            "facts": fact_rows,
            "gap": _gap_text(project, coverage),
            "variant": "lead",
            "source": "来源：Folovo 证据账本；事实与引语见导出附录",
        },
        "notes": "逐条讲事实，再讲缺口；不要把相关性说成因果。",
    }
    steps = _outline_steps(outline)
    def _step_weight(step: Dict[str, Any]) -> int:
        return len([item for item in str(step.get("output") or "").split(" · ") if item and item != "未标证据"])
    active_step = max(steps, key=_step_weight)["no"] if steps else ""
    structure = {
        "component": "workflow.animated-flow",
        "data": {
            "eyebrow": "论证结构 / ARGUMENT",
            "title": "文章的五步论证，每步都有证据",
            "lede": "按已确认大纲展开；没有证据的段落退回补料。",
            "steps": steps,
            "output_label": "本节证据",
            "variant": "focus",
            "active_step": active_step,
            "note_left": f"大纲 {outline_id} · {len(steps)} 节",
            "note_right": f"质量门：{verdict}",
            "source": "来源：Folovo 已确认大纲与证据账本",
        },
        "notes": "按节讲论证链；某节没有证据编号时，明确说这是待补项。",
    }
    deliverables = {
        "component": "product.business-bento",
        "data": {
            "eyebrow": "交付 / DELIVERABLES",
            "title": "一篇成稿，四种可交付形态",
            "lede": "同一套事实，按用途拆开；不改变数字和引语。",
            "variant": "hero",
            "items": [
                {
                    "label": "成稿",
                    "value": f"{word_count} 字",
                    "desc": "已批准的平台成稿；引用与证据附录随稿导出。",
                    "span": "wide",
                    "accent": True,
                },
                {
                    "label": "平台变体",
                    "value": f"{variants} 个",
                    "desc": "同一事实下的结构、长度和语气变体；每个变体独立复核。",
                    "span": "normal",
                    "accent": False,
                },
                {
                    "label": "证据附录",
                    "value": f"{evidence_count} 条",
                    "desc": f"{fact_count} 条事实；来源、引语和口径保留。",
                    "span": "normal",
                    "accent": False,
                },
                {
                    "label": "演示稿",
                    "value": "5 页",
                    "desc": "My Voice 组件渲染的静态 HTML；可打印 PDF，暂不导出 PPTX。",
                    "span": "wide",
                    "accent": False,
                },
            ],
            "source": "来源：Folovo 导出清单；平台变体数量来自项目草稿",
        },
        "notes": "说明每种交付物能做什么、不能做什么；PPTX 尚未实现，不要承诺。",
    }
    closing = {
        "component": "brand.hero-statement",
        "data": {
            "eyebrow": "结论 / TAKEAWAY",
            "statement": closing_statement,
            "lede": "证据、限制和平台变体都在导出包中；发布前由人确认缺口。",
            "proof_points": [
                {"value": verdict_short, "label": "质量门"},
                {"value": str(len(gaps)), "label": "个未覆盖缺口"},
                {"value": str(variants), "label": "个平台变体"},
            ],
            "brand": "FOLOVO / DECK",
            "meta": [platform_name, today],
            "source": "来源：Folovo 质量门与覆盖记录；本页不新增事实",
            "motif": "line",
        },
        "notes": "收束到结论和下一步；如果 verdict 是 PASS_WITH_GAP，明确说出缺口。",
    }
    return {
        "schema": BRIEF_SCHEMA,
        "id": f"folovo-{project_id}-{draft_id}",
        "title": title,
        "subtitle": claim or "证据、限制与下一步",
        "theme": theme,
        "brand": "FOLOVO / DECK",
        "audience": clean_text(project.get("audience") or "", 60),
        "date": today,
        "source_note": "Folovo 证据稿 · 发布前复核",
        "platform": platform,
        "creative": {
            "mode": "structural-draft",
            "design_tier": "structural-draft",
            "concept": "一条从证据到成稿的论证线",
            "motif": "evidence-line",
            "note": "结构草稿：证据、页序与缺口已就位，但未经过 My Voice 的 Creative Direction、视觉参考和 4 页原型评审。对外 BP/发布会/品牌材料请用 My Voice 重做视觉。",
        },
        "source": {
            "project_id": project_id,
            "draft_id": draft_id,
            "outline_id": outline_id,
            "topic_id": topic.get("id") or "",
            "review_verdict": verdict,
            "draft_sha256": review.get("content_sha256") or review_mod.content_sha256(markdown),
            "evidence_count": evidence_count,
            "fact_count": fact_count,
            "independent_sources": independent,
            "gaps": gaps,
        },
        "slides": [hero, evidence, structure, deliverables, closing],
    }


def _write_notes(brief: Dict[str, Any], path: Path) -> None:
    lines = [f"# {brief.get('title') or 'Folovo Deck'}", ""]
    lines.append("> 结构草稿：证据、页序与缺口已就位；未经过 Creative Direction / 视觉参考 / 4 页原型评审。对外 BP、发布会或品牌材料，请用 My Voice 重做视觉。")
    lines.append("")
    if brief.get("subtitle"):
        lines.extend([brief["subtitle"], ""])
    source = brief.get("source") or {}
    lines.append(
        f"- 项目：{source.get('project_id')}｜草稿：{source.get('draft_id')}｜质量门：{source.get('review_verdict')}"
    )
    lines.append(f"- 证据：{source.get('evidence_count')} 条｜事实：{source.get('fact_count')} 条｜独立来源：{source.get('independent_sources')}")
    if source.get("gaps"):
        lines.append(f"- 未覆盖缺口：{'；'.join(source['gaps'])}")
    lines.append("")
    for index, slide in enumerate(brief.get("slides") or [], start=1):
        data = slide.get("data") or {}
        heading = data.get("title") or data.get("statement") or slide.get("component")
        lines.append(f"## {index:02d} · {heading}")
        lines.append("")
        lines.append(f"- 组件：`{slide.get('component')}`")
        if data.get("source"):
            source_text = str(data["source"])
            lines.append(f"- {source_text}" if source_text.startswith("来源：") else f"- 来源：{source_text}")
        if slide.get("notes"):
            lines.append(f"- 讲述：{slide['notes']}")
        lines.append("")
    lines.append("> 本文件由 Folovo 生成。演示稿是静态 HTML；PPTX 尚未实现。")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def export_deck(
    project_id: str,
    draft_id: str = "D1",
    platform: str = "",
    out: str = "",
    theme: str = "",
    render: bool = True,
) -> Dict[str, Any]:
    brief = build_brief(project_id, draft_id, theme=theme or "executive-editorial", platform=platform)
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    notes_path = package / "deck.md"
    html_path = package / "deck.html"
    manifest_path = package / "manifest.json"
    render_manifest = package / "render-manifest.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_notes(brief, notes_path)

    result: Dict[str, Any] = {
        "ok": True,
        "project_id": project_id,
        "draft_id": draft_id,
        "package": str(package),
        "brief": str(brief_path),
        "notes": str(notes_path),
        "html": None,
        "renderer": "skipped",
        "slides": len(brief.get("slides") or []),
        "theme": brief.get("theme"),
    }
    if render:
        home = myvoice_home()
        if not home:
            result["renderer"] = "missing"
            result["hint"] = (
                "未找到 My Voice 渲染器。安装 my-voice 或设置 FOLOVO_MYVOICE_HOME 指向包含 "
                "registry/render_deck.py 的目录；deck-brief.json 已生成，可直接交给 my-voice 渲染。"
            )
            result["ok"] = False
        else:
            cmd = [
                sys.executable,
                str(home / "registry" / "render_deck.py"),
                "--brief",
                str(brief_path),
                "--out",
                str(html_path),
                "--manifest-out",
                str(render_manifest),
                "--json",
            ]
            if brief.get("theme"):
                cmd.extend(["--theme", str(brief["theme"])])
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if completed.returncode != 0:
                result["ok"] = False
                result["renderer"] = "error"
                result["error"] = (completed.stderr or completed.stdout or "renderer failed")[-1200:]
            else:
                try:
                    rendered = json.loads(completed.stdout.strip() or "{}")
                except ValueError:
                    rendered = {}
                if not html_path.exists():
                    result["ok"] = False
                    result["renderer"] = "error"
                    result["error"] = "渲染器返回成功但没有生成 deck.html"
                else:
                    result["renderer"] = "my-voice"
                    result["html"] = str(html_path)
                    result["render"] = rendered

    manifest = {
        "schema": DECK_SCHEMA,
        "project_id": project_id,
        "draft_id": draft_id,
        "platform": brief.get("platform"),
        "title": brief.get("title"),
        "theme": brief.get("theme"),
        "slide_count": len(brief.get("slides") or []),
        "components": [slide.get("component") for slide in brief.get("slides") or []],
        "source": brief.get("source"),
        "creative": brief.get("creative"),
        "brief": str(brief_path),
        "notes": str(notes_path),
        "html": result.get("html"),
        "renderer": result.get("renderer"),
        "generated_at": iso(now_utc()),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    result["manifest"] = str(manifest_path)

    project = load_project(project_id)
    project["last_deck"] = {
        "html": result.get("html"),
        "brief": str(brief_path),
        "manifest": str(manifest_path),
        "theme": brief.get("theme"),
        "slide_count": len(brief.get("slides") or []),
        "renderer": result.get("renderer"),
        "generated_at": manifest["generated_at"],
    }
    projects.save_project(project)
    projects.record_event(
        project_id,
        "deck_exported" if result["ok"] else "deck_export_failed",
        {
            "draft_id": draft_id,
            "html": result.get("html"),
            "renderer": result.get("renderer"),
            "slides": result.get("slides"),
        },
    )
    return result
