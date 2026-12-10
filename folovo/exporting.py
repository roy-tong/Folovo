from __future__ import annotations

import html
import os
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from . import __version__, knowledge, platforms, projects, review
from . import telemetry as _telemetry
from .normalize import clean_text, iso, now_utc
from .projects import read_jsonl
from .platforms import title_of
from .projects import load_project, project_dir, read_json


def export_artifact(project_id: str, draft_id: str = "D1", platform: str = "",
                    out: str = "", language: str = "zh") -> Dict[str, Any]:
    shared = knowledge.shared_artifacts()
    if shared is None:
        raise ValueError("content artifact export requires ovo-lab")
    draft = read_json(project_id, f"drafts/{draft_id}.json", {})
    if not draft:
        raise ValueError("draft does not exist")
    target = platform or draft.get("platform") or ""
    if target != draft.get("platform"):
        draft = read_json(project_id, f"drafts/{draft_id}-{target}.json", {})
    approved = review.check_exportable(project_id, draft)
    if not approved["ok"]:
        raise ValueError(approved["reason"])
    policy = platforms.load_profiles().get(target)
    if not policy:
        raise ValueError("platform profile does not exist")
    review_record = approved["review"]
    content = draft["markdown"]
    project = load_project(project_id)
    source_task = ((project.get("host_context") or {}).get("source") or {}).get("task_id", "")
    if source_task != draft["approved_review"].get("source_task_id", ""):
        raise ValueError("source task changed; approve this draft against the current task")
    approval = draft["approved_review"]
    artifact = shared.require_artifact({
        "schema": shared.CONTENT_ARTIFACT_SCHEMA,
        "artifact_id": "folovo-" + shared.artifact_digest(
            {"project": project_id, "draft": draft["id"], "review": draft["approved_review"]})[-32:],
        "artifact_type": {"x": "social_post", "email": "email"}.get(target, "long_article"),
        "platform": target, "language": language, "content": content,
        "provenance": {
            "content_engine_version": __version__,
            "platform_pack_digest": shared.artifact_digest(policy),
            "prompt_recipe_version": "",
            "source_digest": shared.artifact_digest({"content": content, "review": review_record}),
            "source_task_id": source_task,
        },
        "checks": [{"id": "draft_approval", "verdict": "PASS", "evidence_ref": review_record["id"]},
                   {"id": "quality", "verdict": "PASS" if review_record["verdict"] == "PASS"
                    else "UNCHECKED", "evidence_ref": review_record["id"], "notes": review_record["verdict"]}],
        "approval": {
            "actor": approval.get("actor", ""), "actor_role": approval.get("actor_role", ""),
            "approved_at": approval.get("approved_at") or approval.get("at", ""),
            "review_verdict": approval.get("review_verdict") or review_record.get("verdict", ""),
            "content_sha256": approval.get("content_sha256", ""),
            "review_id": approval.get("review_id", ""),
            "channel": approval.get("channel", ""),
            **({"note": approval["note"]} if approval.get("note") else {}),
            **({"exception_reason": approval["exception_reason"]}
               if approval.get("exception_reason") else {}),
        },
        "status": "draft_ready", "delivery_state": "not_submitted",
    })
    if out:
        with Path(out).expanduser().open("x", encoding="utf-8") as stream:
            json.dump(artifact, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.export.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "export", "stage_id": "artifact",
                             "artifact_type": "document", "artifact_format": "md"})
    return {"artifact": artifact, "digest": shared.artifact_digest(artifact)}


def report_html_path() -> Optional[Path]:
    env = os.environ.get("FOLOVO_REPORT_HTML")
    if env:
        path = Path(env).expanduser()
        return path if path.exists() else None
    candidates = [
        Path(__file__).resolve().parents[4] / "05-工具中心" / "01-单环节能力" / "report-html" / "build_report_html.py",
        Path.home() / "Documents" / "AI 工作台" / "05-工具中心" / "01-单环节能力" / "report-html" / "build_report_html.py",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def _fallback_html(markdown: str, title: str) -> str:
    try:
        from markdown_it import MarkdownIt  # type: ignore

        body = MarkdownIt("commonmark", {"html": False}).enable("table").render(markdown)
    except Exception:
        try:
            import markdown as md_lib  # type: ignore

            body = md_lib.markdown(markdown, extensions=["tables", "fenced_code"])
        except Exception:
            body = "<pre>" + html.escape(markdown) + "</pre>"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>body{{max-width:900px;margin:40px auto;padding:0 20px;font:16px/1.75 -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC",sans-serif;color:#1a1a1a;background:#f7f7f5}}h1,h2,h3{{line-height:1.3}}pre{{background:#f0f0ec;padding:12px;overflow:auto}}code{{background:#f0f0ec;padding:2px 4px}}blockquote{{border-left:3px solid #0f6b4f;margin-left:0;padding-left:14px;color:#555}}a{{color:#0f6b4f}}</style>
</head><body>{body}</body></html>"""


def export_html(project_id: str, draft_id: str = "D1", platform: str = "", out: str = "") -> Dict[str, Any]:
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    if draft.get("status") != "approved":
        raise ValueError("草稿尚未批准；先 approve")
    platform = (platform or draft.get("platform") or "wechat").strip()
    target = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"{draft_id}-{platform}.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        md_path = Path(tmp) / f"{draft_id}-{platform}.md"
        md_result = review.export_draft(project_id, draft_id, platform=platform, out=str(md_path))
        markdown = md_path.read_text(encoding="utf-8")
        title = title_of(markdown) or load_project(project_id).get("title") or draft_id
        script = report_html_path()
        method = "report-html"
        if script:
            completed = subprocess.run(
                [
                    sys.executable, str(script), "-i", str(md_path), "-o", str(target),
                    "--title", title, "--subtitle", f"Folovo · 证据稿 · {iso(now_utc())[:10]}",
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if completed.returncode != 0:
                method = "fallback"
                target.write_text(_fallback_html(markdown, title), encoding="utf-8")
        else:
            method = "fallback"
            target.write_text(_fallback_html(markdown, title), encoding="utf-8")
    _telemetry.emit("capability.completed", status="completed",
                    product_event="content.export.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "export", "stage_id": "html",
                             "artifact_type": "document", "artifact_format": "html"})
    return {"path": str(target), "html_chars": target.stat().st_size, "md_chars": len(markdown), "method": method, "platform": platform}


def r2p_repo_path() -> Optional[Path]:
    env = os.environ.get("FOLOVO_R2P_REPO")
    if env:
        path = Path(env).expanduser()
        return path if path.exists() else None
    path = Path(__file__).resolve().parents[4] / "03-个人与求职" / "个人主页" / "代码仓库" / "research-to-publish"
    return path if path.exists() else None


def _slug(value: str) -> str:
    text = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    return (text[:60] or "folovo")


def _run_r2p(repo: Path, workspace: Path, args: list[str]) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "research_to_publish", "--workspace", str(workspace), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        timeout=120,
    )
    return {
        "args": args,
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip()[-2000:],
        "stderr": completed.stderr.strip()[-2000:],
    }


def export_r2p(
    project_id: str,
    draft_id: str = "D1",
    platform: str = "",
    out: str = "",
    workspace: str = "",
    run: bool = False,
) -> Dict[str, Any]:
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    if draft.get("status") != "approved":
        raise ValueError("草稿尚未批准；先 approve")
    platform = (platform or draft.get("platform") or "wechat").strip()
    package = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"r2p-{draft_id}"
    package.mkdir(parents=True, exist_ok=True)
    md_result = review.export_draft(project_id, draft_id, platform=platform, out=str(package / "draft.md"))
    markdown = (package / "draft.md").read_text(encoding="utf-8")
    evidence = review._evidence_map(project_id)
    facts = read_jsonl(project_id, "facts.jsonl")
    with (package / "evidence.jsonl").open("w", encoding="utf-8") as handle:
        for eid, row in sorted(evidence.items(), key=lambda pair: int(pair[0][1:])):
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
        "project_id": project_id,
        "draft_id": draft_id,
        "platform": platform,
        "title": load_project(project_id).get("title", ""),
        "review": read_json(project_id, "reviews/R1.json", {}).get("verdict"),
        "evidence_count": len(evidence),
        "fact_count": len(facts),
        "variants": exported_variants,
        "skipped_variants": skipped_variants,
        "generated_at": iso(now_utc()),
    }
    write = package / "manifest.json"
    write.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (package / "README.md").write_text(
        "# Folovo → research-to-publish 交付包\n\n"
        "- `draft.md`：已批准的 canonical 稿（含证据附录）\n"
        "- `evidence.jsonl`：E01… 证据映射\n"
        "- `claims.jsonl`：事实/主张台账\n"
        "- `platforms/`：平台变体\n"
        "- `manifest.json`：项目/评审元数据\n\n"
        "r2p 导入示例：\n\n"
        "```bash\n"
        "r2p --workspace <r2p-workspace> init\n"
        "r2p --workspace <r2p-workspace> ingest folovo-evidence --file evidence-bundle.md --label 'Folovo evidence'\n"
        "r2p --workspace <r2p-workspace> topic <topic-id> --title '<title>' --question '<question>' --sources folovo-evidence --channels site wechat xiaohongshu\n"
        "```\n",
        encoding="utf-8",
    )
    result: Dict[str, Any] = {"package": str(package), "markdown": md_result, "run": None}
    if not run:
        return result
    repo = r2p_repo_path()
    if not repo:
        result["run"] = {"error": "research-to-publish repo not found；设置 FOLOVO_R2P_REPO"}
        return result
    workspace_path = Path(workspace).expanduser() if workspace else package / "r2p-workspace"
    workspace_path.mkdir(parents=True, exist_ok=True)
    bundle_lines = ["# Folovo evidence bundle", ""]
    for fact in facts:
        quote = clean_text(fact.get("quote") or fact.get("statement") or "", 500)
        if not quote:
            continue
        bundle_lines.append(f"## {fact.get('fact_id', '')}")
        if fact.get("source_title"):
            bundle_lines.append(fact["source_title"])
        if fact.get("source_url"):
            bundle_lines.append(fact["source_url"])
        bundle_lines.append("")
        bundle_lines.append(quote)
        bundle_lines.append("")
    bundle = package / "evidence-bundle.md"
    bundle.write_text("\n".join(bundle_lines), encoding="utf-8")
    suffix = _slug(project_id)[:40]
    case_id = f"tv-{suffix}-{_slug(draft_id)}"
    topic_id = f"tv-{suffix}"
    logs = []
    logs.append(_run_r2p(repo, workspace_path, ["init"]))
    logs.append(_run_r2p(repo, workspace_path, ["ingest", case_id, "--file", str(bundle), "--label", "Folovo evidence"]))
    logs.append(_run_r2p(repo, workspace_path, ["topic", topic_id, "--title", manifest["title"] or topic_id, "--question", manifest["title"] or "Folovo content task", "--sources", case_id, "--channels", "site", "wechat", "xiaohongshu"]))
    topic_path = workspace_path / "topics" / topic_id / "topic.json"
    if topic_path.exists():
        topic = json.loads(topic_path.read_text(encoding="utf-8"))
        claims = []
        for index, fact in enumerate(facts[:30], start=1):
            quote = clean_text(fact.get("quote") or fact.get("statement") or "", 500)
            if not quote or quote not in bundle.read_text(encoding="utf-8"):
                continue
            claims.append({
                "id": f"c{index:02d}",
                "text": quote,
                "boundary": "Folovo 自动抽取；请人工复核",
                "kind": "fact",
                "evidence": [{"source": case_id, "quote": quote}],
            })
        topic["claims"] = claims
        topic_path.write_text(json.dumps(topic, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        logs.append(_run_r2p(repo, workspace_path, ["brief", topic_id]))
    result["run"] = {"workspace": str(workspace_path), "case_id": case_id, "topic_id": topic_id, "logs": logs}
    return result
