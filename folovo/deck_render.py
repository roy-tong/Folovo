"""Deck rendering: HTML shells, My Taste execution and atomic publication."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import creative as creative_mod
from . import design as design_mod
from . import factcheck, knowledge, platforms, projects
from .deck_audit import enforce_deck_review, run_deck_review
from .file_lock import FileLock
from .normalize import iso, now_utc
from .projects import load_project, project_dir
from .slide_plan import (
    DECK_SCHEMA,
    _VisibleText,
    DRAFT_TIER,
    TIER_NOTES,
    audit_brief,
    build_brief,
    build_review_document,
    plan_from_brief,
)


# Call through the facade so callers that patch ``folovo.deck.document_renderer``
# (documented compatibility surface) keep working.
def document_renderer():
    from . import deck

    return deck.document_renderer()


def mytaste_home():
    from . import deck

    return deck.mytaste_home()


def renderer_identity(record, executable=None):
    from . import deck

    return deck.renderer_identity(record, executable)

def _write_notes(brief: Dict[str, Any], path: Path) -> None:
    creative = brief.get("creative") or {}
    tier = str(creative.get("design_tier") or DRAFT_TIER)
    lines = [f"# {brief.get('title') or 'Folovo Deck'}", ""]
    lines.append(f"> {tier} · {creative.get('note') or TIER_NOTES[DRAFT_TIER]}")
    if creative.get("creative_unavailable"):
        lines.append(f"> 创意版未启用：{creative['creative_unavailable']}")
    if creative.get("review", {}).get("status"):
        lines.append(f"> 创意验收状态：{creative['review']['status']}（签核前不得对外称已完成创意设计）")
    lines.append("")
    if brief.get("subtitle"):
        lines.extend([brief["subtitle"], ""])
    source = brief.get("source") or {}
    lines.append(
        f"- 项目：{source.get('project_id')}｜草稿：{source.get('draft_id')}｜复核结果："
        + {"PASS": "通过", "PASS_WITH_GAP": "通过，有未覆盖缺口", "FAIL": "未通过", "UNREVIEWED": "未复核"}.get(
            str(source.get("review_verdict") or ""), str(source.get("review_verdict") or "未复核"))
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


def _note_render(renderer: str, ok: bool, error: str) -> None:
    """记一次渲染结果：my-taste / builtin 接上了记 ok，缺渲染器/超时/报错各记各的。"""
    from . import capability_log

    if renderer in ("my-taste", "builtin") and ok:
        status, fallback = "ok", ""
    elif renderer == "skipped":
        status, fallback = "ok", ""
    elif renderer == "missing":
        status, fallback = "fallback", "未找到 My Taste 渲染器，只生成了 deck-brief.json"
    else:
        status, fallback = "failed", error or f"渲染器返回 {renderer}"
    capability_log.record("deck_renderer", status=status, fallback=fallback,
                          detail=renderer)


def render_builtin_deck(
    brief: Dict[str, Any],
    out_dir: Any,
    *,
    pptx: bool = False,
) -> Dict[str, Any]:
    """Render a component brief to built-in measured HTML (and optional editable PPTX) without My Taste."""
    deck_plan = knowledge._load("deck_plan")
    slide_renderer = knowledge._load("slide_renderer")
    if deck_plan is None or slide_renderer is None:
        raise RuntimeError("缺少内置 Deck 渲染器（ovo_content.deck_plan / slide_renderer）")
    plan = plan_from_brief(brief, compile_boxes=True)
    target = Path(out_dir).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    theme = str(plan.theme or brief.get("theme") or "executive-editorial")
    colors = slide_renderer.load_theme_colors(theme, mytaste_home())
    html_path = target / "deck.html"
    from . import deck_studio as _deck_studio
    rendered = _deck_studio.render_builtin_studio_slides(plan, brief, theme, html_path)
    if rendered is None:
        slide_fragments = [
            {"label": page.label or f"{page.index:02d}", "title": page.title, "role": page.role,
             "theme": page.theme or theme, "track": page.track,
             "html": deck_plan.render_page_boxes_html(page.boxes, colors) if page.boxes else page.html}
            for page in plan.pages
        ]
        rendered = slide_renderer.render_html_deck(
            plan.title or str(brief.get("title") or "Folovo Deck"), slide_fragments,
            theme=theme, colors=colors, out_path=html_path, canvas=plan.canvas,
        )
    manifest = dict(rendered["rendered_manifest"], html=str(html_path.resolve()))
    render_manifest_path = target / "render-manifest.json"
    render_manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    out: Dict[str, Any] = {
        "ok": True,
        "renderer": "builtin",
        "html": str(html_path),
        "render_manifest": str(render_manifest_path),
        "rendered_manifest": manifest,
        "renderer_identity": rendered["renderer_identity"],
        "slides": len(plan.pages),
        "theme": theme,
        "plan_schema": plan.schema,
    }
    if pptx:
        from .renderers.pptx import render_powerpoint

        pptx_path = target / "deck.pptx"
        box_pages = [page.boxes for page in plan.pages]
        notes = [page.notes or "" for page in plan.pages]
        render_powerpoint(pptx_path, box_pages, colors, notes)
        out["pptx"] = str(pptx_path)
    return out


def _creative_text(slides: List[Dict[str, Any]]) -> str:
    parser = _VisibleText()
    for slide in slides:
        parser.feed(str(slide.get("html") or ""))
    return "\n".join(parser.parts)


def _creative_shell_with_report(
    title: str, css: str, slides: List[Dict[str, Any]], canvas: Dict[str, Any],
    theme: str = "executive-editorial", themes_css: str = "", *,
    source: str = "folovo-creative", source_version: str = "",
) -> tuple:
    """Render measured deck via shared slide_renderer and capture HTML safety provenance."""
    from ovo_content import slide_renderer

    if hasattr(slide_renderer, "render_measured_deck_with_report"):
        return slide_renderer.render_measured_deck_with_report(
            title, css, slides, canvas, theme=theme, themes_css=themes_css,
            source=source, source_version=source_version)
    html_doc = slide_renderer.render_measured_deck(
        title, css, slides, canvas, theme=theme, themes_css=themes_css)
    return html_doc, {"mode": "sanitized", "allow_external_resources": False,
                      "source": source, "source_version": source_version}


def _creative_shell(title: str, css: str, slides: List[Dict[str, Any]],
                    canvas: Dict[str, Any], theme: str = "executive-editorial",
                    themes_css: str = "") -> str:
    return _creative_shell_with_report(title, css, slides, canvas, theme=theme, themes_css=themes_css)[0]


def _creative_brief_for_renderer(brief: Dict[str, Any],
                                  slides: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One brief for all three page modes; custom pages stay host-authored."""
    rows = []
    mixed = False
    for slide in slides:
        component = str(slide.get("component") or "").strip()
        mode = str(slide.get("mode") or "").strip().lower()
        if component:
            page_mode = "composition" if mode in ("composition", "compose", "组合") else "standard"
            mixed = mixed or page_mode != "custom"
            row = {"mode": page_mode, "component": component,
                   "data": slide.get("data") if isinstance(slide.get("data"), dict) else {}}
            if slide.get("theme"):
                row["theme"] = str(slide["theme"])
            if isinstance(slide.get("style"), dict):
                row["style"] = slide["style"]
            if slide.get("css"):
                row["css"] = str(slide.get("css"))
            rows.append(row)
        else:
            rows.append({"mode": "custom", "html": str(slide.get("html") or ""),
                         "css": str(slide.get("css") or ""),
                         "theme": str(slide.get("theme") or "")})
    if mixed:
        return {
            "schema": "my-taste.deck-brief/1",
            "id": str(brief.get("id") or "folovo-creative"),
            "title": str(brief.get("title") or "Folovo Creative Deck"),
            "subtitle": str(brief.get("subtitle") or ""),
            "theme": str(brief.get("theme") or "dark"),
            "brand": "FOLOVO / DECK",
            "slides": rows,
        }
    return {
        "schema": "my-taste.creative-brief/1",
        "title": str(brief.get("title") or "Folovo Creative Deck"),
        "theme": str(brief.get("theme") or "dark"),
        "slides": [{"html": row["html"], "theme": row.get("theme") or "dark",
                    "css": row.get("css") or ""} for row in rows],
    }


def _render_creative_with_mytaste(brief: Dict[str, Any], slides: List[Dict[str, Any]],
                                  package: Path) -> Dict[str, Any]:
    """Render creative pages through the My Taste document_renderer, if available."""
    for value in [brief.get("theme")] + [slide.get("theme") for slide in slides]:
        theme = design_mod.normalize_theme(str(value or ""))
        if theme and theme not in design_mod.THEMES:
            raise ValueError("theme must be one of %s (or light/dark)"
                             % ", ".join(design_mod.THEMES))
    renderer = document_renderer()
    if not renderer.get("available"):
        return {"ok": False, "reason": str(renderer.get("reason") or "renderer_missing")}
    render_brief = _creative_brief_for_renderer(brief, slides)
    staging = Path(tempfile.mkdtemp(prefix=".creative-render-", dir=str(package)))
    staged_brief = staging / "creative-brief.json"
    staged_html = staging / "deck.html"
    staged_manifest = staging / "render-manifest.json"
    staged_brief.write_text(json.dumps(render_brief, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    executables = [row for row in (renderer.get("executables") or []) if isinstance(row, dict)]
    selected = None
    if str(render_brief.get("schema") or "") == "my-taste.creative-brief/1":
        selected = next((row for row in executables
                         if str(row.get("path") or "").endswith("render_creative.py")), None)
    selected = selected or (executables[0] if executables else {})
    executable = str(selected.get("path") or "")
    if not executable:
        shutil.rmtree(staging, ignore_errors=True)
        return {"ok": False, "reason": "renderer_executable_missing"}
    cmd = [sys.executable, executable, "--brief", str(staged_brief),
           "--out", str(staged_html), "--manifest-out", str(staged_manifest), "--json"]
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Taste renderer 180 秒内未返回；创意稿未发布")
    if completed.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Taste renderer 失败：%s"
                         % (completed.stderr or completed.stdout or "unknown error")[-800:])
    error = _executable_change_error(renderer, selected)
    if error:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(error)
    if not staged_html.is_file() or staged_html.stat().st_size <= 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Taste renderer 返回成功但没有生成本次 HTML")
    if not staged_manifest.is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("My Taste renderer 返回成功但没有生成 render-manifest.json")
    try:
        rendered_manifest = json.loads(staged_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("render-manifest.json 无效：%s" % exc)
    if int(rendered_manifest.get("slide_count") or 0) != len(slides):
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("render-manifest.json 页数与提交不一致")
    page_modes = [
        "custom" if not slide.get("component")
        else ("composition" if str(slide.get("mode") or "").strip().lower()
              in ("composition", "compose", "组合") else "standard")
        for slide in slides
    ]
    rendered_manifest = dict(rendered_manifest, page_modes=page_modes)
    html_path = package / "deck.html"
    manifest_path = package / "render-manifest.json"
    shutil.move(str(staged_html), str(html_path))
    rendered_manifest = dict(rendered_manifest, html=str(html_path.resolve()))
    staged_manifest.write_text(json.dumps(rendered_manifest, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    shutil.move(str(staged_manifest), str(manifest_path))
    shutil.rmtree(staging, ignore_errors=True)
    return {
        "ok": True,
        "html": str(html_path),
        "render_manifest": str(manifest_path),
        "rendered_manifest": rendered_manifest,
        "renderer_identity": renderer_identity(renderer, selected),
        "page_modes": page_modes,
    }


def apply_creative(project_id: str, draft_id: str, response: Dict[str, Any],
                   *, out: str = "") -> Dict[str, Any]:
    """Render a host-designed creative deck without prescribing its pages."""
    brief = build_brief(project_id, draft_id, tier="creative")
    if (brief.get("creative") or {}).get("status") != "awaiting_host_design":
        reason = (brief.get("creative") or {}).get("creative_unavailable") or "Creative Direction unavailable"
        raise ValueError(reason)
    plan = (brief.get("creative") or {}).get("plan") or {}
    checked = creative_mod.check_response(plan, response)
    concept = checked["concept"]
    references = checked["visual_references"]
    slides = response.get("slides") or []
    source_text = json.dumps(brief.get("material") or {}, ensure_ascii=False)
    allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", source_text))
    visible = _creative_text(slides)
    unsupported = sorted(set(re.findall(r"\d+(?:\.\d+)?%?", visible)) - allowed_numbers)
    if unsupported:
        raise ValueError("creative deck contains numbers absent from source material: %s" %
                         ", ".join(unsupported))
    metric_binding = factcheck.check_metric_bindings(
        (brief.get("material") or {}).get("facts") or [], visible)
    if metric_binding["findings"]:
        raise ValueError("creative deck binds numbers to the wrong metric: %s" %
                         "; ".join(metric_binding["blockers"]))
    review_doc = build_review_document(brief, response=response, slides=slides)
    deck_review = enforce_deck_review(review_doc, response)
    acknowledgement = deck_review.get("acknowledgement") or ""
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    # 审查文档与结论一起留档：换机器重放时，看到的规则和当时的声明是一样的。
    review_path = package / "deck-review.json"
    review_path.write_text(json.dumps(
        {"document": review_doc, "result": deck_review,
         "acknowledgement": acknowledgement}, ensure_ascii=False, indent=2), encoding="utf-8")
    # 创意规划随稿件一起留档：谁按哪版模块、哪些字段是宿主写的、哪些仍然空着。
    plan_path = package / "creative-plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    plan_digest = "sha256:" + hashlib.sha256(
        json.dumps(plan, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    qa = dict(plan.get("visual_qa_contract") or {})
    mechanical = [dict(row) for row in qa.get("mechanical") or []]
    for row in mechanical:
        if row.get("check") == "numbers_traceable":
            row["status"] = ("passed" if metric_binding["status"] == "checked"
                             else "passed_existence_only")
            row["detail"] = metric_binding["detail"]
            row["metric_binding"] = {
                "status": metric_binding["status"],
                "structured_facts": metric_binding["structured_facts"],
                "checked": metric_binding["checked"],
            }
    qa["mechanical"] = mechanical
    qa["metric_binding"] = {
        "status": metric_binding["status"],
        "structured_facts": metric_binding["structured_facts"],
        "checked": metric_binding["checked"],
        "detail": metric_binding["detail"],
    }
    direction = {"concept": concept, "visual_references": references,
                 "module": plan.get("module") or {},
                 "slides": [{"title": str(slide.get("title") or ""),
                             "mode": str(slide.get("mode") or "Custom")} for slide in slides],
                 "contract": checked.get("filled") or {},
                 "open_fields": checked.get("open_fields") or [],
                 "visual_qa_contract": qa,
                 "plan": {"path": str(plan_path), "digest": plan_digest,
                          "module_version": (plan.get("module") or {}).get("version")},
                 "status": "pending_visual_qa"}
    (package / "creative-direction.json").write_text(
        json.dumps(direction, ensure_ascii=False, indent=2), encoding="utf-8")
    css = str(response.get("css") or "")
    canvas = review_doc.get("canvas") or {"width": 1600, "height": 900}
    themes_css = ""
    home = mytaste_home()
    if home:
        try:
            themes_css = (Path(home) / "assets" / "themes.css").read_text(encoding="utf-8")
        except OSError:
            themes_css = ""
    html, html_safety_report = _creative_shell_with_report(
        str(brief.get("title") or "Folovo Creative Deck"), css, slides, canvas,
        theme=str(brief.get("theme") or "executive-editorial"), themes_css=themes_css,
        source=str(brief.get("source") or "folovo-creative"),
        source_version=str((plan.get("module") or {}).get("version") or ""))
    html_path = package / "deck.html"
    html_path.write_text(html, encoding="utf-8")
    renderer_name = "ovo_content"
    notes_path = package / "deck.md"
    notes_path.write_text("\n".join(["# %s" % (brief.get("title") or "Creative Deck"), "",
                                     concept, ""] + ["## %s" % (slide.get("title") or "Slide")
                                      for slide in slides]) + "\n", encoding="utf-8")
    manifest = {
        "schema": DECK_SCHEMA, "project_id": project_id, "draft_id": draft_id,
        "slide_count": len(slides), "components": [],
        "source": brief.get("source"), "creative": {
            "design_tier": "creative", "status": "pending_visual_qa",
            "concept": concept, "review": {"status": "pending_human_signoff"},
            "module": plan.get("module") or {},
            "plan": str(plan_path), "plan_digest": plan_digest,
            "module_version": (plan.get("module") or {}).get("version"),
            "open_fields": checked.get("open_fields") or [],
        },
        "brief": str(brief_path), "plan": str(plan_path),
        "notes": str(notes_path), "html": str(html_path),
        "html_sha256": html_safety_report.get("html_sha256", ""),
        "html_safety": html_safety_report,
        "metric_binding": qa.get("metric_binding"),
        "deck_review": {"path": str(review_path),
                        "verdict": deck_review.get("verdict"),
                        "status": deck_review.get("status"),
                        "counts": deck_review.get("counts"),
                        "unchecked": deck_review.get("unchecked") or [],
                        "acknowledgement": acknowledgement},
        "renderer": renderer_name, "generated_at": iso(now_utc()),
        "boundary": "宿主已生成实际 HTML；视觉质量、事实复核和负责人签核仍是独立验收",
    }
    manifest["page_modes"] = [
        "custom" if not slide.get("component")
        else ("composition" if str(slide.get("mode") or "").strip().lower()
              in ("composition", "compose", "组合") else "standard")
        for slide in slides
    ]
    manifest_path = package / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    project = load_project(project_id)
    project["last_deck"] = {"html": str(html_path), "brief": str(brief_path),
                            "manifest": str(manifest_path), "plan": str(plan_path),
                            "slide_count": len(slides),
                            "renderer": "host", "creative_status": "pending_visual_qa",
                            "generated_at": manifest["generated_at"]}
    projects.save_project(project)
    projects.record_event(project_id, "creative_deck_submitted",
                          {"draft_id": draft_id, "slides": len(slides),
                           "html": str(html_path), "status": "pending_visual_qa",
                           "renderer": renderer_name})
    return {"ok": True, "project_id": project_id, "draft_id": draft_id,
            "package": str(package), "brief": str(brief_path), "notes": str(notes_path),
            "html": str(html_path), "manifest": str(manifest_path), "plan": str(plan_path),
            "renderer": renderer_name, "slides": len(slides), "design_tier": "creative",
            "creative_status": "pending_visual_qa", "visual_qa": "required",
            "open_fields": checked.get("open_fields") or [],
            "deck_review": deck_review, "deck_review_path": str(review_path),
            "audit_hint": ("" if deck_review.get("verdict") != "UNCHECKED" else
                           "版式审查未完成：缺 %s。用浏览器打开 deck.html 后读取 window.__deckLayout，"
                           "作为 deck.measurements 重新提交，字号与版心才会被判定。"
                           % ", ".join(deck_review.get("unchecked") or [])),
            "boundary": manifest["boundary"]}


def _validate_render_output(html_path: Path, render_manifest: Path,
                            brief: Dict[str, Any]) -> tuple:
    if not html_path.is_file():
        return None, "渲染器返回成功但没有生成本次 deck.html"
    try:
        html_bytes = html_path.read_bytes()
    except OSError as exc:
        return None, "deck.html 不可读：%s" % exc
    if not html_bytes.strip():
        return None, "渲染器生成了空 deck.html"
    if not render_manifest.is_file():
        return None, "渲染器返回成功但没有生成本次 render-manifest.json"
    try:
        rendered_manifest = json.loads(render_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, "render-manifest.json 无效：%s" % exc
    if not isinstance(rendered_manifest, dict):
        return None, "render-manifest.json 必须是对象"
    expected = {
        "schema": "my-taste.deck-manifest/1",
        "title": brief.get("title") or "",
        "theme": brief.get("theme") or "executive-editorial",
        "slide_count": len(brief.get("slides") or []),
        "components": [slide.get("component") for slide in brief.get("slides") or []],
        "html": str(html_path.resolve()),
    }
    for key, value in expected.items():
        actual = rendered_manifest.get(key)
        if key == "html" and actual:
            actual = str(Path(str(actual)).expanduser().resolve())
        if actual != value:
            return None, "render-manifest.json 与本次 brief/output 不匹配：%s" % key
    return rendered_manifest, ""


def _executable_change_error(renderer: Dict[str, Any],
                             expected: Optional[Dict[str, Any]] = None) -> str:
    expected = expected or (renderer.get("executables") or [{}])[0]
    try:
        path = Path(str(expected.get("path") or "")).resolve(strict=True)
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        return "renderer executable 执行后不可复读：%s" % exc
    if str(path) != str(expected.get("path") or "") or digest != expected.get("sha256"):
        return "renderer executable changed during rendering; output rejected"
    return ""


@contextmanager
def _render_publication_lock(package: Path):
    with FileLock(package / ".render-publish.lock"):
        yield


def _publish_render_output(staging: Path, html_path: Path, render_manifest: Path,
                           rendered_manifest: Dict[str, Any]) -> Dict[str, Any]:
    published = dict(rendered_manifest, html=str(html_path.resolve()))
    staged_manifest = staging / "render-manifest.json"
    staged_html = staging / "deck.html"
    staged_manifest.write_text(json.dumps(published, ensure_ascii=False, indent=2), encoding="utf-8")
    previous_html = staging / "previous.html"
    previous_manifest = staging / "previous-render-manifest.json"
    with _render_publication_lock(html_path.parent):
        html_quarantined = False
        manifest_quarantined = False
        html_published = False
        manifest_published = False
        try:
            if html_path.exists():
                html_path.replace(previous_html)
                html_quarantined = True
            if render_manifest.exists():
                render_manifest.replace(previous_manifest)
                manifest_quarantined = True
            staged_html.replace(html_path)
            html_published = True
            staged_manifest.replace(render_manifest)
            manifest_published = True
        except OSError:
            if html_published:
                html_path.unlink()
            if manifest_published:
                render_manifest.unlink()
            if html_quarantined:
                previous_html.replace(html_path)
            if manifest_quarantined:
                previous_manifest.replace(render_manifest)
            raise
    return published


def export_deck(
    project_id: str,
    draft_id: str = "D1",
    platform: str = "",
    out: str = "",
    theme: str = "",
    render: bool = True,
    tier: str = "",
    creative: Optional[Dict[str, Any]] = None,
    renderer: str = "auto",
    builtin_fallback: bool = True,
    pptx: bool = False,
) -> Dict[str, Any]:
    if creative is not None:
        return apply_creative(project_id, draft_id, creative, out=out)
    brief = build_brief(project_id, draft_id, theme=theme or "executive-editorial",
                        platform=platform, tier=tier)
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"deck-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    brief_path = package / "deck-brief.json"
    notes_path = package / "deck.md"
    html_path = package / "deck.html"
    manifest_path = package / "manifest.json"
    render_manifest = package / "render-manifest.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_notes(brief, notes_path)
    layout_audit = audit_brief(brief)
    deck_review = run_deck_review(build_review_document(brief))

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
        # 这次导出走的是哪一档：draft / professional / creative（含是否被降级）。
        "design_tier": (brief.get("creative") or {}).get("design_tier"),
        "tier_requested": (brief.get("creative") or {}).get("requested"),
        # 这次导出按哪一版平台口径生成：知识包升级后可复现当时的判断依据。
        "knowledge": platforms.knowledge_source(),
        "layout_audit": layout_audit,
        "deck_review": deck_review,
        # 每个检查器各报各的：语言/边界 0 错误不等于版式通过。
        "verification": {
            "deck_review": {
                "verdict": deck_review.get("verdict"),
                "counts": deck_review.get("counts"),
                "unchecked": deck_review.get("unchecked") or [],
            },
            "layout_audit": {
                "issues": layout_audit.get("count", 0),
                "kinds": sorted({str(row.get("kind")) for row in layout_audit.get("issues") or []}),
            },
            "not_covered": ["事实真实性", "视觉审美", "外部采用"],
            "note": "这两项只覆盖版式与对账；语言与证据边界另跑 ovo_content language/boundary",
        },
    }
    if render and (brief.get("creative") or {}).get("status") == "awaiting_host_design":
        # 创意规划先落盘：宿主拿到的是「哪些字段已按证据填好、哪些还得自己写」，
        # 不是一句「等设计」。
        plan = (brief.get("creative") or {}).get("plan") or {}
        plan_path = package / "creative-plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        result["plan"] = str(plan_path)
        result["open_fields"] = list(plan.get("pending") or [])
        result["ok"] = False
        result["renderer"] = "host_required"
        result["hint"] = (
            "创意版需要宿主按 creative-plan.json 的 pending 字段写概念、母题和视觉参考，"
            "再提交自由页面；不自动套固定模板"
        )
    elif render and str(renderer or "auto").strip().lower() == "builtin":
        built = render_builtin_deck(brief, package, pptx=pptx)
        result["renderer"] = "builtin"
        result["html"] = built["html"]
        result["render_manifest"] = built["render_manifest"]
        result["rendered_manifest"] = built["rendered_manifest"]
        result["renderer_identity"] = built["renderer_identity"]
        if built.get("pptx"):
            result["pptx"] = built["pptx"]
    elif render:
        requested_renderer = str(renderer or "auto").strip().lower()
        ext_renderer = document_renderer()
        if not ext_renderer.get("available"):
            if builtin_fallback and requested_renderer != "my-taste":
                built = render_builtin_deck(brief, package, pptx=pptx)
                result["renderer"] = "builtin"
                result["html"] = built["html"]
                result["render_manifest"] = built["render_manifest"]
                result["rendered_manifest"] = built["rendered_manifest"]
                result["renderer_identity"] = built["renderer_identity"]
                if built.get("pptx"):
                    result["pptx"] = built["pptx"]
            else:
                result["renderer"] = "missing"
                result["hint"] = (
                    "未找到 manifest 声明且带 executable 的外部 My Taste 渲染器。"
                    "默认路径请使用内置共享渲染器（renderer='auto'/'builtin'）；如需外部渲染器，请配置带 executable 的 manifest。"
                )
                if ext_renderer.get("reason"):
                    result["error"] = str(ext_renderer["reason"])
                result["ok"] = False
        else:
            result["renderer_identity"] = renderer_identity(ext_renderer)
            executable = str(ext_renderer["executables"][0]["path"])
            staging = Path(tempfile.mkdtemp(prefix=".render-", dir=str(package)))
            staged_brief = staging / "deck-brief.json"
            staged_html = staging / "deck.html"
            staged_manifest = staging / "render-manifest.json"
            staged_brief.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
            cmd = [
                sys.executable,
                executable,
                "--brief",
                str(staged_brief),
                "--out",
                str(staged_html),
                "--manifest-out",
                str(staged_manifest),
                "--json",
            ]
            if brief.get("theme"):
                cmd.extend(["--theme", str(brief["theme"])])
            try:
                try:
                    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
                except subprocess.TimeoutExpired:
                    completed = None
                    result["ok"] = False
                    result["renderer"] = "timeout"
                    result["error"] = (
                        "渲染器 180 秒内未返回；deck-brief.json 和讲者备注已保留，可重试或手动渲染")
                if completed is not None:
                    if completed.returncode != 0:
                        result["ok"] = False
                        result["renderer"] = "error"
                        result["error"] = (completed.stderr or completed.stdout or "renderer failed")[-1200:]
                    else:
                        try:
                            rendered = json.loads(completed.stdout.strip() or "{}")
                        except ValueError:
                            rendered = {}
                        error = _executable_change_error(ext_renderer)
                        checked_manifest = None
                        if not error:
                            checked_manifest, error = _validate_render_output(
                                staged_html, staged_manifest, brief)
                        if not error:
                            try:
                                checked_manifest = _publish_render_output(
                                    staging, html_path, render_manifest, checked_manifest)
                            except OSError as exc:
                                error = "渲染输出发布失败：%s" % exc
                        if error:
                            result["ok"] = False
                            result["renderer"] = "error"
                            result["error"] = error
                        else:
                            result["renderer"] = "my-taste"
                            result["html"] = str(html_path)
                            result["render_manifest"] = str(render_manifest)
                            result["render"] = rendered
                            result["rendered_manifest"] = checked_manifest
            finally:
                shutil.rmtree(staging, ignore_errors=True)

    _note_render(result.get("renderer") or "skipped", result.get("ok") is True,
                 str(result.get("error") or ""))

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
        "layout_audit": layout_audit,
        "deck_review": deck_review,
        "verification": result.get("verification"),
        "brief": str(brief_path),
        "notes": str(notes_path),
        "html": result.get("html"),
        "render_manifest": result.get("render_manifest"),
        "renderer": result.get("renderer"),
        "renderer_identity": result.get("renderer_identity"),
        "generated_at": iso(now_utc()),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    result["manifest"] = str(manifest_path)

    project = load_project(project_id)
    project["last_deck"] = {
        "html": result.get("html"),
        "brief": str(brief_path),
        "manifest": str(manifest_path),
        "render_manifest": result.get("render_manifest"),
        "theme": brief.get("theme"),
        "slide_count": len(brief.get("slides") or []),
        "renderer": result.get("renderer"),
        "renderer_identity": result.get("renderer_identity"),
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
    from . import contracts as _contracts
    _contracts.attach_deck_c01(result, project_id, draft_id, brief)
    return result
