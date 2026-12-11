"""Project one approved draft into Markdown, HTML, shared artifacts and r2p packages.

Every format compiles the same canonical document IR exactly once; the legacy
report-html subprocess and the research-to-publish launcher are gone. A caller
that wants r2p receives a plain handoff package and runs r2p itself.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional

from . import projects, review
from . import telemetry as _telemetry
from .document_ir import CompiledDocument, compile_document
from .normalize import clean_text, iso, now_utc
from .projects import load_project, project_dir, read_json, read_jsonl
from .renderers import artifact as artifact_renderer
from .renderers import blog as blog_renderer
from .renderers import md as md_renderer


def _document(project_id: str, draft_id: str = "D1", platform: str = "") -> tuple:
    _, draft, target_platform = review.approved_source(project_id, draft_id, platform)
    project = load_project(project_id)
    source_task = ((project.get("host_context") or {}).get("source") or {}).get("task_id", "")
    evidence = review._evidence_map(project_id)
    review_record = review._review_for_draft(project_id, draft)
    title = (project.get("title") or draft.get("title")
             or (draft.get("markdown") or "").splitlines()[0].lstrip("# ").strip() or draft_id)
    document = compile_document(project_id, draft, evidence, title, review_record, source_task)
    return document, project, review_record, target_platform


def export_artifact(project_id: str, draft_id: str = "D1", platform: str = "",
                    out: str = "", language: str = "zh") -> Dict[str, Any]:
    document, project, review_record, _ = _document(project_id, draft_id, platform)
    artifact = artifact_renderer.build_artifact(document, project, review_record, language)
    if out:
        with Path(out).expanduser().open("x", encoding="utf-8") as stream:
            json.dump(artifact, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    from .knowledge import shared_artifacts

    shared = shared_artifacts()
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.export.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "export", "stage_id": "artifact",
                             "artifact_type": "document", "artifact_format": "md"})
    return {"artifact": artifact, "digest": shared.artifact_digest(artifact)}


def export_html(project_id: str, draft_id: str = "D1", platform: str = "", out: str = "",
                theme: str = "") -> Dict[str, Any]:
    document, project, _, target_platform = _document(project_id, draft_id, platform)
    from . import design as design_mod, knowledge
    chosen_theme = theme or design_mod.plan_for_project(project, format_name="html").get("theme") or "cloud-teal"
    html = blog_renderer.render_blog(document, theme=chosen_theme)
    target = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"{draft_id}-{target_platform}.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    compat_mod = knowledge._load("frontend_compat")
    compat = compat_mod.audit_article_html(html, base_dir=target.parent) if compat_mod is not None else {}
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.export.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "export", "stage_id": "html",
                             "artifact_type": "document", "artifact_format": "html"})
    return {"path": str(target), "html_chars": target.stat().st_size,
            "md_chars": len(document.markdown), "method": "compiled-document",
            "platform": target_platform, "theme": chosen_theme,
            "frontend_compat": compat, "document": document.manifest()}


def _slug(value: str) -> str:
    text = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    return (text[:60] or "folovo")


def export_r2p(
    project_id: str,
    draft_id: str = "D1",
    platform: str = "",
    out: str = "",
    workspace: str = "",
    run: bool = False,
) -> Dict[str, Any]:
    document, project, _, target_platform = _document(project_id, draft_id, platform)
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"r2p-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    markdown = md_renderer.render_markdown(document, review._evidence_map(project_id))
    (package / "draft.md").write_text(markdown, encoding="utf-8")
    facts = read_jsonl(project_id, "facts.jsonl")
    with (package / "evidence.jsonl").open("w", encoding="utf-8") as handle:
        for eid, row in sorted(document.sources.items(), key=lambda pair: int(pair[0][1:])):
            handle.write(json.dumps({"evidence_id": eid, **row}, ensure_ascii=False) + "\n")
    with (package / "claims.jsonl").open("w", encoding="utf-8") as handle:
        for fact in facts:
            handle.write(json.dumps(fact, ensure_ascii=False) + "\n")
    variants_dir = package / "platforms"
    variants_dir.mkdir(exist_ok=True)
    exported_variants = []
    skipped_variants = []
    for path in sorted(project_dir(project_id).glob(f"drafts/{draft_id}-*.md")):
        variant_doc = read_json(project_id, f"drafts/{path.stem}.json", {})
        status = review.check_exportable(project_id, variant_doc)
        if not status["ok"]:
            skipped_variants.append({"draft_id": path.stem, "reason": status["reason"]})
            continue
        (variants_dir / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        exported_variants.append(path.stem)
    manifest = {
        "schema": "folovo.r2p-package/1",
        "project_id": project_id,
        "draft_id": draft_id,
        "platform": target_platform,
        "title": document.title,
        "document_sha256": document.content_sha256,
        "review": read_json(project_id, "reviews/R1.json", {}).get("verdict"),
        "evidence_count": len(document.sources),
        "fact_count": len(facts),
        "variants": exported_variants,
        "skipped_variants": skipped_variants,
        "generated_at": iso(now_utc()),
    }
    (package / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (package / "README.md").write_text(
        "# Folovo → research-to-publish 交付包\n\n"
        "- `draft.md`：已批准的 canonical 稿（含证据附录）\n"
        "- `evidence.jsonl`：E01… 证据映射\n"
        "- `claims.jsonl`：事实/主张台账\n"
        "- `platforms/`：平台变体\n"
        "- `manifest.json`：项目/评审元数据\n\n"
        "Folovo 只生成交付包，不再启动 r2p；由调用方自行导入。\n",
        encoding="utf-8",
    )
    result: Dict[str, Any] = {"package": str(package), "markdown": {
        "path": str(package / "draft.md"), "chars": len(markdown),
        "platform": target_platform, "draft_id": document.draft_id}, "run": None}
    if run:
        result["run"] = {
            "error": "Folovo no longer launches research-to-publish; hand off the package and run r2p yourself.",
        }
    return result
