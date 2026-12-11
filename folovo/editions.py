"""Compile approved Markdown once per source, then project it into reading and speaking formats.

Four legacy export paths (report-html, r2p, deck and editions) now share one
canonical document IR. Renderers only project the IR; approval, citations,
sources and block identities are checked once, here.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from . import projects, review
from . import telemetry as _telemetry
from .document_ir import (
    Block,
    CompiledDocument,
    approval_snapshot,
    bytes_digest,
    compile_blocks,
    compile_document,
    extract_sources,
    is_http_url,
)
from .renderers import blog as blog_renderer
from .renderers import wechat as wechat_renderer

SCHEMA = "folovo.editions-manifest/1"
TARGETS = ("wechat", "blog", "deck", "pptx")

# Backwards-compatible aliases kept for internal callers/tests.
_digest = bytes_digest
_source_link = is_http_url
_sources = extract_sources


def _document(project_id: str, draft_id: str, channel: str, evidence: Dict[str, Any],
              source_task: str) -> CompiledDocument:
    _, draft, _ = review.approved_source(project_id, draft_id, channel)
    if channel and channel != draft.get("platform"):
        raise ValueError(f"平台稿归属不符 {channel}")
    approved_task = (draft.get("approved_review") or {}).get("source_task_id", "")
    if source_task and approved_task != source_task:
        raise ValueError("source task changed; approve this draft against the current task")
    blocks = compile_blocks(draft["markdown"], evidence)
    title = blocks[0].text if blocks[0].kind == "h1" else projects.load_project(project_id).get("title") or draft.get("id") or "D1"
    review_status = review.check_exportable(project_id, draft)
    review_record = review_status.get("review") or {}
    return compile_document(project_id, draft, evidence, title, review_record, source_task)


def export_editions(project_id: str, draft_id: str = "D1", platform: str = "",
                    out: str = "", targets: Optional[List[str]] = None) -> Dict[str, Any]:
    targets = list(TARGETS) if targets is None else targets
    if (not isinstance(targets, list) or not targets or any(t not in TARGETS for t in targets)
            or len(set(targets)) != len(targets)):
        raise ValueError("targets 必须是 wechat、blog、deck、pptx 中不重复的目标")
    if not re.fullmatch(r"[\w-]+", draft_id) or (platform and not re.fullmatch(r"[\w-]+", platform)):
        raise ValueError("无效的稿件或平台标识")
    root = projects.project_dir(project_id) / "exports"
    dest = Path(out).expanduser().absolute() if out else root / f"{draft_id}-editions-{uuid4().hex[:10]}"
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"请使用新的导出目录 {dest}")
    project = projects.load_project(project_id)
    source_task = ((project.get("host_context") or {}).get("source") or {}).get("task_id", "")
    evidence = review._evidence_map(project_id)
    documents: Dict[str, CompiledDocument] = {}
    bindings: Dict[str, str] = {}
    for target in targets:
        channel = target if target in ("wechat", "blog") else platform
        document = _document(project_id, draft_id, channel, evidence, source_task)
        key = document.draft_id
        previous = documents.get(key)
        if previous is not None and previous.content_sha256 != document.content_sha256:
            raise ValueError("同一稿件标识出现冲突版本")
        documents[key] = document
        bindings[target] = key
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".editions-") as tmp:
        stage = Path(tmp) / "package"
        stage.mkdir()
        from . import design as design_mod, knowledge
        project_theme = design_mod.plan_for_project(project).get("theme") or "cloud-teal"
        compat_mod = knowledge._load("frontend_compat")
        frontend_compat: Dict[str, Any] = {}
        for target in ("wechat", "blog"):
            if target in bindings:
                document = documents[bindings[target]]
                text = (wechat_renderer.render_wechat(document, theme=project_theme) if target == "wechat"
                        else blog_renderer.render_blog(document, theme=project_theme))
                (stage / f"{target}.html").write_text(text, encoding="utf-8")
                if compat_mod is not None:
                    frontend_compat[target] = (
                        compat_mod.audit_wechat_html(text, base_dir=stage) if target == "wechat"
                        else compat_mod.audit_article_html(text, base_dir=stage)
                    )
        presentation: Dict[str, Any] = {}
        if "deck" in bindings or "pptx" in bindings:
            from .renderers.slides import render_slides

            key = bindings.get("deck") or bindings["pptx"]
            presentation = render_slides(stage, dest, documents[key], targets, theme=project_theme)
            if compat_mod is not None and (stage / "deck.html").is_file():
                frontend_compat["deck"] = compat_mod.audit_deck_html(
                    (stage / "deck.html").read_text(encoding="utf-8"), base_dir=stage
                )
        for target, key in bindings.items():
            channel = target if target in ("wechat", "blog") else platform
            _, current, _ = review.approved_source(project_id, draft_id, channel)
            if (current["id"] != key
                    or current["approved_review"]["content_sha256"] != documents[key].content_sha256
                    or current["approved_review"]["review_id"] != documents[key].review_id):
                raise ValueError("导出期间批准稿已变化，请重新导出")
        if review._evidence_map(project_id) != evidence:
            raise ValueError("导出期间来源已变化，请重新导出")
        files = {f.name: bytes_digest(f.read_bytes()) for f in stage.iterdir() if f.is_file()}
        manifest = {
            "schema": SCHEMA,
            "project": project_id,
            "theme": project_theme,
            "targets": bindings,
            "documents": {key: document.manifest() for key, document in documents.items()},
            "presentation": presentation,
            "frontend_compat": frontend_compat,
            "sha256": files,
            "status": "pending_visual_qa",
        }
        (stage / "editions.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        stage.rename(dest)
    _telemetry.emit(
        "capability.completed",
        status="completed",
        product_event="content.export.completed",
        details={
            "phase": "export",
            "stage_id": "editions",
            "artifact_type": "editions_bundle",
            "artifact_format": ",".join(targets),
        },
    )
    return {
        "schema": SCHEMA,
        "path": str(dest),
        "manifest": str(dest / "editions.json"),
        "targets": bindings,
        "files": list(files),
        "pages": len(presentation.get("pages", [])),
        "deck_review": presentation.get("deck_review"),
        "status": manifest["status"],
    }
