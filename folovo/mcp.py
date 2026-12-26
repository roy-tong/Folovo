from __future__ import annotations

import json
import re
import sys
from typing import Any, Dict, List, Optional

from . import __version__, agent, deck, delivery, evaluation, exporting, generate, ingest, intake, platforms, projects, research, review as review_mod, store
from .feeds import describe as describe_feeds
from .pipeline import load_run, run_sweep
from .mcp_validation import error_reply as _mcp_error_reply, validate_tool_input as _validate_mcp_input
from .sources import FEEDS, SOURCE_REGISTRY

SERVER_NAME = "folovo"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}
SERVER_INSTRUCTIONS = (
    "Folovo (OVO Lab, content production) exposes twelve high-level tools over one workflow. "
    "Agent-native control: after every user action call folovo_next and follow its next_tool/next_command; do not hardcode the workflow. "
    "Use folovo_context for known task context and folovo_apply for host-produced semantic stages. Existing sufficient material may enter directly at the needed stage; polish skips research/topics/outline. "
    "The full article workflow remains folovo_start -> folovo_draft (intake/task confirmation/topics/outline/draft) -> folovo_review -> folovo_export; folovo_export format=deck is optional. "
    "Scenario entries: direct-polish uses folovo_start with intent=polish, then folovo_draft action=confirm_task, folovo_apply and folovo_next; open-host-collaboration uses folovo_context, folovo_apply and folovo_next; creative-deck-delivery uses folovo_export format=deck with a creative tier and host creative input. Every workflow step returns next_tool and next_args, and both are always among the twelve listed tools. "
    "Folovo is early preview, L2/L3 acceptance has not passed, and it is not a delegated service. Studio Deck and editions support editable 16:9 PPTX alongside HTML; independent human visual QA remains pending. "
    "Human gates follow the project mode: copilot asks the user to select the topic and confirm the outline; delegated and managed let the host confirm those two steps from the stated goal, while the task card and final draft always require explicit human approval. Never auto-approve a draft. "
    "Blind evaluation is ovo-eval CLI-only (`python3 -m ovo_eval ...`) and requires an actual independent human reviewer; the producing agent must never self-certify review or adoption. "
    "Ask at most 3 questions per turn, explain why, offer defaults/examples, and record assumptions. For discovery, prefer host-agent search: folovo_research action=search_plan, use the host's WebSearch/WebFetch, then folovo_research action=add_sources; a paid search API is only a headless fallback. "
    "Platform variants may change structure/length/tone but never facts, numbers or quotes. "
    "Signal collection (sweep, sources, history, trend, read_run) is an optional plugin under folovo_research actions, not the product narrative. "
    "Always cite original links; rank_score is a relative ordering score, not credibility."
)

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "folovo_start",
        "description": "Create a content project from an article, product, company, event, random text or file. Returns questions/task card; does not auto-research.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string"},
                "type": {"type": "string", "default": "auto"},
                "project": {"type": "string"},
                "file": {"type": "string"},
                "url": {"type": "string"},
                "platform": {"type": "string"},
                "audience": {"type": "string"},
                "length": {"type": "integer"},
                "intent": {"type": "string", "description": "polish/take/news/article/report/deck"},
                "context": {"type": "object", "description": "bounded host context"},
                "defaults": {"type": "boolean", "default": False}
            },
        },
    },
    {
        "name": "folovo_next",
        "description": "Agent-native control surface: return the single next action, whether it needs user confirmation, question cards or next command. Call after every user action instead of hardcoding the workflow.",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"}, "planning": {"type": "object"}},
            "required": ["project"]},
    },
    {
        "name": "folovo_research",
        "description": "One research surface. action=run expands the evidence ledger; search_plan returns host search queries; add_sources appends URLs; accept_gap records an explicit gap; coverage reads evidence coverage; sweep runs the optional Signal collection; sources/history/trend/read_run read local Signal data.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {"type": "string", "enum": [
                    "run", "search_plan", "add_sources", "accept_gap", "coverage",
                    "sweep", "sources", "history", "trend", "read_run"]},
                "preview": {"type": "boolean", "default": False},
                "sources": {"type": "string", "default": "auto"},
                "days": {"type": "integer", "default": 30},
                "max_items": {"type": "integer", "default": 60},
                "add_urls": {"type": "array", "items": {"type": "string"}},
                "urls": {"type": "array", "items": {"type": "string"}},
                "kind": {"type": "string", "enum": ["web_article", "official", "media", "community"],
                         "default": "web_article"},
                "note": {"type": "string"},
                "limit": {"type": "integer", "default": 8},
                "query": {"type": "string"},
                "en": {"type": "string"},
                "feeds": {"type": "array", "items": {"type": "string"}},
                "profiles": {"type": "array", "items": {"type": "string"}},
                "db": {"type": "string"},
                "no_db": {"type": "boolean", "default": False},
                "out": {"type": "string", "default": "./runs"},
                "run_dir": {"type": "string"},
            },
        },
    },
    {
        "name": "folovo_draft",
        "description": "One drafting surface. action=intake/answer/task_card/confirm_task drives guided intake; action=topics/select_topic/outline/confirm_outline/draft runs the writing chain. Human gates stay explicit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {"type": "string", "enum": [
                    "intake", "answer", "task_card", "confirm_task",
                    "topics", "select_topic", "outline", "confirm_outline", "draft", "direct_deliver"]},
                "question_id": {"type": "string"},
                "value": {"type": "string"},
                "count": {"type": "integer", "default": 5},
                "no_model": {"type": "boolean", "default": False},
                "topic": {"type": "string"},
                "topic_id": {"type": "string"},
                "sections": {"type": "integer", "default": 5},
                "outline": {"type": "string", "default": "O1"},
                "platforms": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_review",
        "description": "Review or request approval. action=review runs citation, number, source-diversity and platform-fit checks. action=approve never approves: MCP only returns the terminal command for the named human.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "draft_id": {"type": "string", "default": "D1"},
                "action": {"type": "string", "enum": ["review", "approve"], "default": "review"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_export",
        "description": "Export an approved draft, run risk-tiered direct_deliver, export storyboard_handoff, or compose a Studio Deck (format=md/html/both/artifact/editions/deck/r2p/studio/studio_catalog/direct_deliver/storyboard_handoff). editions writes WeChat, blog, HTML slides and editable PPTX; deck emits ovo.deck-review/1; creative tier stays pending_visual_qa; studio compiles ovo.deck-studio/1 with 3-stage Art Director, delivery modes (stage_keynote/executive_read/qa_sandbox), Keynote automated motion (keynote_motion + scenario_morph/auto-sweep before_after_slider/auto-glide frame_scrubber & 60fps spherical panorama — avoid multi-slider simulation labs on stage), and optional ovo.media-binding/1 file SHA-256 verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "draft_id": {"type": "string", "default": "D1"},
                "platform": {"type": "string"},
                "format": {"type": "string", "enum": [
                    "md", "html", "both", "artifact", "editions", "deck", "r2p", "studio", "studio_catalog",
                    "studio_directions", "direct_deliver", "storyboard_handoff"], "default": "md"},
                "out": {"type": "string"},
                "targets": {"type": "array", "minItems": 1, "uniqueItems": True,
                            "items": {"enum": ["wechat", "blog", "deck", "pptx"]}},
                "html_out": {"type": "string"},
                "workspace": {"type": "string"},
                "run": {"type": "boolean", "default": False},
                "theme": {"type": "string"},
                "style": {"type": "string"},
                "frameless": {"type": "boolean"},
                "rhythm": {"type": "string", "enum": ["unified", "editorial-contrast", "darkroom-keynote", "gallery-light"]},
                "render": {"type": "boolean", "default": True},
                "pdf": {"type": "boolean", "default": False},
                "pptx": {"type": "boolean", "default": False},
                "animate_pptx": {"type": "boolean", "default": False},
                "png_dir": {"type": "string"},
                "audit": {"type": "boolean", "default": False},
                "redline": {"type": "string"},
                "tier": {"type": "string", "enum": ["structural-draft", "professional", "creative"]},
                "creative": {"type": "object", "description": "host creative direction and free-form slides"},
                "studio_spec": {"type": ["object", "string"], "description": "ovo.deck-studio/1 spec dict or JSON path"},
                "media_binding": {"type": ["object", "string"], "description": "optional ovo.media-binding/1 manifest dict or JSON path for SHA-256 asset verification"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_status",
        "description": "Project status, evidence coverage, next step, shared task result and the professional delivery loop. action=status (default) or task_result; action=delivery exposes coverage, spine, path, request, check, measure, pdf-check, ready, accept and false-ready.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "action": {"type": "string", "enum": ["status", "task_result", "delivery"]},
                "delivery_action": {"type": "string", "enum": [
                    "coverage", "coverage-check", "spine", "path", "request", "check",
                    "measure", "pdf-check", "audit", "diff", "status", "ready", "accept", "false-ready"]},
                "profile": {"type": "string", "default": "bp-investor"},
                "gold": {"type": "string"},
                "references": {"type": "string"},
                "result": {"type": "string"},
                "html": {"type": "string"},
                "file": {"type": "string"},
                "old": {"type": "string"},
                "new": {"type": "string"},
                "mode": {"type": "string", "enum": ["auto", "brief", "creative"]},
                "redline": {"type": "string"},
                "redline_terms": {"type": "array", "items": {"type": "string"}},
                "pdf_out": {"type": "string"},
                "png_dir": {"type": "string"},
                "out": {"type": "string"},
                "chrome": {"type": "string"},
                "measure": {"type": "boolean"},
                "pdf": {"type": "string"},
                "expect_pages": {"type": "integer"},
                "design_check": {"type": "string"},
                "actor": {"type": "string"},
                "reject": {"type": "boolean"},
                "reason": {"type": "string"},
                "artifact": {"type": "string"},
                "modified": {"type": "boolean"},
                "exception": {"type": "boolean"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_project",
        "description": "Project lifecycle. action=list lists projects; action=mode reads/sets copilot, delegated or managed; action=watch creates/inspects/runs an explicit due-project watch; action=profile reports the install profile. Detection only; none of these proves a deck passed review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "mode", "watch", "profile"]},
                "project": {"type": "string"},
                "mode": {"type": "string", "enum": ["copilot", "delegated", "managed"]},
                "watch_action": {"type": "string", "enum": ["create", "status", "run", "pause", "resume"]},
                "interval_hours": {"type": "number"},
                "by": {"type": "string"},
                "now": {"type": "string"},
                "require": {"type": "string", "enum": ["core", "professional", "creative"]},
            },
            "required": ["action"],
        },
    },
    {
        "name": "folovo_context",
        "description": "Apply bounded host context (/2 patch/replace/remove or legacy /1) or import Askovo seven-node reasoning (action=import_askovo_reasoning).",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"}, "context": {"type": "object"},
            "action": {"type": "string", "enum": ["apply", "import_askovo_reasoning"]},
            "askovo_reasoning": {"type": ["object", "string"]}}, "required": ["project"]},
    },
    {
        "name": "folovo_apply",
        "description": "Submit a host-generated semantic result for seed_analyze, topics, outline, draft or platform_adapt. Echo the prompt pack host_context_revision in response; omission means revision 0 and is rejected by newer projects. Normal validation and human gates still apply.",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"},
            "stage": {"type": "string", "enum": ["seed_analyze", "topics", "outline", "draft", "platform_adapt"]},
            "response": {"type": "object", "description": "Stage payload. For stage=draft, include non-empty string markdown (field name is markdown, not body_markdown) and echo host_context_revision from the prompt pack."}, "provenance": {"type": "object"}},
            "required": ["project", "stage", "response"]},
    },
    {
        "name": "folovo_platforms",
        "description": "List platform profiles.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "folovo_editorial_memory",
        "description": "Read verified adoption decisions/notes or manage local My Voice / My Taste preference learning (action=summary|record_feedback|synthesize|status|rollback).",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["summary", "record_feedback", "synthesize", "status", "rollback"], "default": "status"},
            "runs": {"type": "array", "items": {"type": "string"}}, "owner": {"type": "string"},
            "publications": {"type": "array", "items": {"type": "string"}}, "store_dir": {"type": "string"},
            "kind": {"type": "string"}, "decision": {"type": "string"}, "category": {"type": "string"},
            "before": {}, "after": {}, "reason": {"type": "string"}, "event_id": {"type": "string"}}},
    },
]
from .mcp_validation import apply_schema_contracts as _apply_schema_contracts  # noqa: E402
_apply_schema_contracts(TOOLS)

#: Old names stay callable for one release but are not listed by ``tools/list``.
_LEGACY_ACTIONS = {
    "folovo_sweep": ("folovo_research", {"action": "sweep"}),
    "folovo_sources": ("folovo_research", {"action": "sources"}),
    "folovo_history": ("folovo_research", {"action": "history"}),
    "folovo_trend": ("folovo_research", {"action": "trend"}),
    "folovo_read_run": ("folovo_research", {"action": "read_run"}),
    "folovo_intake": ("folovo_draft", {"action": "intake"}),
    "folovo_answer": ("folovo_draft", {"action": "answer"}),
    "folovo_task_card": ("folovo_draft", {"action": "task_card"}),
    "folovo_confirm_task": ("folovo_draft", {"action": "confirm_task"}),
    "folovo_search_plan": ("folovo_research", {"action": "search_plan"}),
    "folovo_add_sources": ("folovo_research", {"action": "add_sources"}),
    "folovo_accept_gap": ("folovo_research", {"action": "accept_gap"}),
    "folovo_topics": ("folovo_draft", {"action": "topics"}),
    "folovo_select_topic": ("folovo_draft", {"action": "select_topic"}),
    "folovo_outline": ("folovo_draft", {"action": "outline"}),
    "folovo_confirm_outline": ("folovo_draft", {"action": "confirm_outline"}),
    "folovo_approve": ("folovo_review", {"action": "approve"}),
    "folovo_export_r2p": ("folovo_export", {"format": "r2p"}),
    "folovo_deck": ("folovo_export", {"format": "deck"}),
    "folovo_delivery": ("folovo_status", {"action": "delivery"}),
    "folovo_mode": ("folovo_project", {"action": "mode"}),
    "folovo_watch": ("folovo_project", {"action": "watch"}),
    "folovo_profile": ("folovo_project", {"action": "profile"}),
}


def _respond(request_id: Any, result: Any = None, error: Optional[Dict[str, Any]] = None) -> None:
    payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _tool_result(text: str, is_error: bool = False) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _dump(payload: Any, limit: int = 18000) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)[:limit]


def _call_research(arguments: Dict[str, Any]) -> Dict[str, Any]:
    action = str(arguments.get("action") or "run")
    project = str(arguments.get("project") or "")
    if action == "sweep":
        query = str(arguments.get("query", "")).strip()
        if not query:
            return _tool_result("query 不能为空", is_error=True)
        result = run_sweep(
            query=query,
            days=int(arguments.get("days", 7) or 7),
            limit=int(arguments.get("limit", 60) or 60),
            sources=str(arguments.get("sources", "auto") or "auto"),
            en_query=arguments.get("en") or None,
            feeds=arguments.get("feeds") or None,
            profiles=arguments.get("profiles") or None,
            db_path=arguments.get("db") or None,
            write_db=not bool(arguments.get("no_db", False)),
            out=str(arguments.get("out", "./runs") or "./runs"),
        )
        counts = result.get("manifest", {}).get("counts", {})
        header = (
            f"运行目录：{result['run_dir']}\n"
            f"条目：{counts.get('returned', 0)}（原始 {counts.get('raw', 0)}，"
            f"去重后 {counts.get('deduped', 0)}），中文 {counts.get('zh', 0)}，"
            f"多源共同报道 {counts.get('clusters', 0)} 组\n\n"
        )
        return _tool_result(header + result.get("brief", ""))
    if action == "sources":
        return _tool_result(_dump({
            "sources": SOURCE_REGISTRY,
            "feeds": FEEDS,
            "feed_profiles": describe_feeds(),
            "note": "中文覆盖：AIHOT + AI News Radar + 中文 RSS；RSSHub/公众号用 profiles 追加。",
        }))
    if action == "history":
        rows = store.history(
            db_path=arguments.get("db") or None,
            query=arguments.get("query") or None,
            days=int(arguments.get("days", 30) or 30),
            limit=int(arguments.get("limit", 50) or 50),
        )
        return _tool_result(_dump(rows))
    if action == "trend":
        query = str(arguments.get("query", "")).strip()
        if not query:
            return _tool_result("query 不能为空", is_error=True)
        rows = store.trend(
            query=query,
            db_path=arguments.get("db") or None,
            days=int(arguments.get("days", 30) or 30),
        )
        lines = ["| 日期 | 看到 | 新增 |", "| --- | ---: | ---: |"]
        for row in rows:
            lines.append(f"| {row['day']} | {row['seen']} | {row['new']} |")
        if not rows:
            lines.append("| — | 0 | 0 |")
        return _tool_result("\n".join(lines))
    if action == "read_run":
        run_dir = str(arguments.get("run_dir", "")).strip()
        if not run_dir:
            return _tool_result("run_dir 不能为空", is_error=True)
        data = load_run(run_dir)
        text = data.get("brief", "") or "没有 brief.md"
        manifest = _dump(data.get("manifest", {}))
        return _tool_result(text + "\n\n## manifest\n\n```json\n" + manifest + "\n```")
    if action == "search_plan":
        return _tool_result(_dump(research.search_plan(project, limit=int(arguments.get("limit", 8) or 8))))
    if action == "add_sources":
        result = research.add_sources(project, arguments.get("urls") or [],
                                      kind=str(arguments.get("kind") or "web_article"))
        return _tool_result(_dump(result, 16000))
    if action == "accept_gap":
        result = research.accept_gap(project, note=str(arguments.get("note") or ""))
        return _tool_result(_dump(result))
    if action == "coverage":
        context = generate.load_context(project)
        return _tool_result(_dump(context["coverage"]))
    result = research.run_research(
        project,
        preview=bool(arguments.get("preview", False)),
        sources=str(arguments.get("sources", "auto") or "auto"),
        days=int(arguments.get("days", 30) or 30),
        max_items=int(arguments.get("max_items", 60) or 60),
        add_urls=arguments.get("add_urls") or None,
    )
    return _tool_result(_dump({
        "coverage": result["coverage"], "queries": result["queries"],
        "items": result["items"][:10],
    }))


def _call_draft(arguments: Dict[str, Any]) -> Dict[str, Any]:
    action = str(arguments.get("action") or "draft")
    if action == "direct_deliver":
        from . import risk_delivery
        res = risk_delivery.handle_mcp_export("direct_deliver", arguments)
        return _tool_result(_dump(res), is_error=not res.get("ok"))
    project = str(arguments.get("project") or "")
    if action == "intake":
        payload = projects.load_project(project)
        return _tool_result(_dump({
            "questions": intake.next_questions(payload),
            "task_card": intake.build_task_card(payload),
        }))
    if action == "answer":
        result = intake.record_answer(project, str(arguments["question_id"]), str(arguments["value"]))
        return _tool_result(_dump(result))
    if action == "task_card":
        return _tool_result(_dump(intake.task_card(project)))
    if action == "confirm_task":
        return _tool_result(_dump(intake.confirm_task(project)))
    if action == "topics":
        topics = generate.generate_topics(
            project, count=int(arguments.get("count", 5) or 5),
            use_model=not bool(arguments.get("no_model", False)))
        return _tool_result(_dump(topics))
    if action == "select_topic":
        topic = generate.select_topic(project, str(arguments["topic_id"]))
        return _tool_result(_dump(topic))
    if action == "outline":
        outline = generate.generate_outline(
            project, topic_id=arguments.get("topic") or None,
            sections=int(arguments.get("sections", 5) or 5),
            use_model=not bool(arguments.get("no_model", False)),
        )
        return _tool_result(_dump(outline))
    if action == "confirm_outline":
        outline = generate.confirm_outline(project, str(arguments.get("outline_id", "O1") or "O1"))
        return _tool_result(_dump(outline))
    result = generate.generate_draft(
        project, outline_id=str(arguments.get("outline", "O1") or "O1"),
        platforms=arguments.get("platforms") or None,
        use_model=not bool(arguments.get("no_model", False)),
    )
    return _tool_result(_dump({"draft": result["draft"], "variants": result["variants"]}))


def _call_review(arguments: Dict[str, Any]) -> Dict[str, Any]:
    project = str(arguments["project"])
    draft_id = str(arguments.get("draft_id", "D1") or "D1")
    if str(arguments.get("action") or "review") == "approve":
        return _tool_result(json.dumps({
            "status": "human_confirmation_required", "approved": False,
            "project": project, "draft_id": draft_id,
            "message": "MCP 不能代替本人批准；请让具名用户在终端运行下面的命令。",
            "next_command": f"folovo approve {project} {draft_id} --actor <name>",
        }, ensure_ascii=False, indent=2))
    review = review_mod.review_draft(project, draft_id)
    return _tool_result(_dump(review))


def _call_export(arguments: Dict[str, Any]) -> Dict[str, Any]:
    fmt = str(arguments.get("format", "md") or "md")
    out = str(arguments.get("out") or "")
    if fmt in ("direct_deliver", "storyboard_handoff"):
        from . import risk_delivery
        res = risk_delivery.handle_mcp_export(fmt, arguments)
        return _tool_result(_dump(res), is_error=(fmt == "direct_deliver" and not res.get("ok")))
    if fmt == "studio_catalog":
        from . import deck_studio
        return _tool_result(_dump(deck_studio.studio_catalog()))
    if fmt == "studio_directions":
        from . import deck_studio
        ctx = arguments.get("studio_spec") if isinstance(arguments.get("studio_spec"), dict) else {}
        if not ctx and arguments.get("project"):
            ctx = {"title": str(arguments.get("project") or "")}
        return _tool_result(_dump(deck_studio.propose_directions(ctx or None)))
    if fmt == "studio":
        from . import deck_studio
        spec = arguments.get("studio_spec") or arguments.get("creative") or ""
        result = deck_studio.compose_deck(
            spec, out_dir=out, theme=str(arguments.get("theme", "") or ""),
            style=str(arguments.get("style", "") or ""), rhythm=str(arguments.get("rhythm", "") or ""),
            frameless=arguments.get("frameless") if "frameless" in arguments else None,
            pdf=bool(arguments.get("pdf", False)), pptx=bool(arguments.get("pptx", False)),
            animate_pptx=bool(arguments.get("animate_pptx", False)),
            png_dir=str(arguments.get("png_dir", "") or ""), audit=bool(arguments.get("audit", False)),
            redline_path=str(arguments.get("redline", "") or ""),
            media_binding=arguments.get("media_binding") or None,
        )
        return _tool_result(_dump(result), is_error=not result.get("ok"))
    project = str(arguments["project"])
    draft_id = str(arguments.get("draft_id") or "D1")
    platform = str(arguments.get("platform") or "")
    if fmt == "editions":
        from .editions import export_editions
        return _tool_result(_dump(export_editions(project, draft_id, platform, out,
                                                  arguments.get("targets"))))
    if fmt == "deck":
        result = deck.export_deck(
            project, draft_id, platform=platform, out=out,
            theme=str(arguments.get("theme", "") or ""),
            render=bool(arguments.get("render", True)),
            tier=str(arguments.get("tier", "") or ""),
            creative=arguments.get("creative"),
        )
        return _tool_result(_dump(result), is_error=not result.get("ok"))
    if fmt == "r2p":
        result = exporting.export_r2p(
            project, draft_id, platform=platform, out=out,
            workspace=str(arguments.get("workspace", "") or ""),
            run=bool(arguments.get("run", False)),
        )
        return _tool_result(_dump(result))
    results: Dict[str, Any] = {}
    if fmt == "artifact":
        results = exporting.export_artifact(project, draft_id, platform, out)
    if fmt in ("md", "both"):
        results["markdown"] = review_mod.export_draft(
            project, draft_id, platform=platform, out=out)
    if fmt in ("html", "both"):
        results["html"] = exporting.export_html(
            project, draft_id, platform=platform,
            out=str(arguments.get("html_out") or ""))
    return _tool_result(_dump(results))


def _call_delivery(arguments: Dict[str, Any]) -> Dict[str, Any]:
    action = str(arguments.get("delivery_action") or arguments.get("action") or "").strip()
    project = str(arguments.get("project") or "").strip()
    if action in ("false-ready", "measure", "pdf-check", "audit", "diff"):
        if action == "measure":
            result = delivery.measure_html(str(arguments.get("html") or ""),
                                           chrome=str(arguments.get("chrome") or ""))
        elif action == "pdf-check":
            result = delivery.check_pdf(str(arguments.get("pdf") or ""),
                                        expect_pages=int(arguments.get("expect_pages") or 0))
        elif action == "audit":
            from . import deck_workbench
            result = deck_workbench.audit_deck_file(
                str(arguments.get("file") or arguments.get("html") or ""),
                mode=str(arguments.get("mode") or "auto"),
                redline_path=str(arguments.get("redline") or ""),
                redline_terms=arguments.get("redline_terms") or None,
                pdf_out=str(arguments.get("pdf_out") or ""),
                png_dir=str(arguments.get("png_dir") or ""),
                expect_pages=int(arguments.get("expect_pages") or 0),
                chrome=str(arguments.get("chrome") or ""),
                out=str(arguments.get("out") or ""),
            )
        elif action == "diff":
            from . import deck_workbench
            result = deck_workbench.diff_deck_files(
                str(arguments.get("old") or ""), str(arguments.get("new") or ""),
                chrome=str(arguments.get("chrome") or ""))
        else:
            result = delivery.false_ready_summary()
    elif not project:
        return _tool_result("project 不能为空", is_error=True)
    elif action == "coverage":
        result = delivery.build_coverage(project, profile=str(arguments.get("profile") or "bp-investor"))
    elif action == "coverage-check":
        result = delivery.check_coverage(project, str(arguments.get("gold") or ""))
    elif action == "spine":
        result = delivery.build_spine(project)
    elif action == "path":
        result = delivery.select_path(project)
    elif action == "request":
        result = delivery.build_design_request(project, references_path=str(arguments.get("references") or ""))
    elif action == "check":
        result = delivery.check_design_result(
            project, str(arguments.get("result") or ""), measure=bool(arguments.get("measure", False)))
    elif action == "status":
        result = delivery.delivery_state(project)
    elif action == "ready":
        result = delivery.mark_ready(project, design_check_path=str(arguments.get("design_check") or ""))
    elif action == "accept":
        result = delivery.record_acceptance(
            project, not bool(arguments.get("reject", False)), str(arguments.get("actor") or ""),
            reason=str(arguments.get("reason") or ""), artifact=str(arguments.get("artifact") or ""),
            modified=bool(arguments.get("modified", False)),
            allow_exception=bool(arguments.get("exception", False)))
    else:
        return _tool_result("未知 delivery action：%s" % action, is_error=True)
    return _tool_result(_dump(result))


def _call_project(arguments: Dict[str, Any]) -> Dict[str, Any]:
    action = str(arguments.get("action") or "list")
    if action == "list":
        return _tool_result(_dump(projects.list_projects()))
    if action == "mode":
        from . import modes
        return _tool_result(_dump(modes.apply(str(arguments.get("project") or ""),
                                             str(arguments.get("mode") or ""))))
    if action == "watch":
        from . import watch
        watch_action = str(arguments.get("watch_action") or "")
        project = str(arguments.get("project") or "")
        now = arguments.get("now")
        if watch_action == "create":
            row = watch.create(project, interval_hours=float(arguments.get("interval_hours") or 24),
                               by=str(arguments.get("by") or ""), now=now)
        elif watch_action == "status":
            row = watch.status(project, now=now)
        elif watch_action == "run":
            row = {"runs": watch.run(project, now=now)}
        elif watch_action in ("pause", "resume"):
            row = watch.pause(project, paused=watch_action == "pause")
        else:
            raise ValueError("unknown watch action")
        return _tool_result(_dump(row))
    from . import profile
    payload = profile.detect()
    required = str(arguments.get("require") or "core")
    payload["required"] = required
    payload["meets_required"] = profile.meets(required, payload)
    return _tool_result(_dump(payload))


def _call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    arguments = dict(arguments or {})
    if name == "folovo_watch":
        arguments["watch_action"] = arguments.get("watch_action") or arguments.get("action") or ""
        arguments["action"] = "watch"
    elif name == "folovo_delivery":
        arguments["delivery_action"] = arguments.get("delivery_action") or arguments.get("action") or ""
        arguments["action"] = "delivery"
    if name in _LEGACY_ACTIONS:
        name, defaults = _LEGACY_ACTIONS[name]
        for key, value in defaults.items():
            arguments.setdefault(key, value)
    arguments = _validate_mcp_input(name, arguments, TOOLS)
    if name == "folovo_start":
        source = str(arguments.get("url") or arguments.get("input") or "").strip()
        seed_article = None
        urls = []
        if arguments.get("file"):
            seed_article = ingest.read_file(str(arguments["file"]))
            source = seed_article.get("text", "") or str(arguments["file"])
            urls = [str(arguments["file"])]
        elif source and re.match(r"^https?://", source, re.I):
            seed_article = ingest.fetch_article(source)
            source = seed_article.get("text", "") or source
            urls = [str(arguments.get("url") or arguments.get("input"))]
        seed_type = ingest.detect_seed_type(source, urls, str(arguments.get("type", "auto") or "auto"))
        title = (seed_article or {}).get("title") or ingest.seed_title(source, urls[0] if urls else None)
        project = projects.create_project(
            source, seed_type=seed_type, title=title,
            project_id=arguments.get("project") or None,
            platform=arguments.get("platform") or None,
            audience=arguments.get("audience") or None,
            length=arguments.get("length") or None,
            urls=urls, seed_article=seed_article,
            intent=arguments.get("intent") or None,
            host_context=arguments.get("context") or None,
        )
        if arguments.get("defaults"):
            project = intake.apply_defaults(project["id"])
            intake.confirm_task(project["id"])
            project = projects.load_project(project["id"])
        payload = {"project": project, "questions": intake.next_questions(project),
                   "task_card": intake.build_task_card(project)}
        return _tool_result(_dump(payload))
    if name == "folovo_context":
        if arguments.get("action") == "import_askovo_reasoning" or "askovo_reasoning" in arguments:
            from . import risk_delivery
            return _tool_result(_dump(risk_delivery.handle_mcp_context(arguments)))
        from . import host_context
        result = host_context.apply_to_project(
            str(arguments["project"]), arguments.get("context") or {})
        return _tool_result(_dump(result))
    if name == "folovo_apply":
        result = generate.apply_response(
            str(arguments["project"]), str(arguments["stage"]),
            arguments.get("response") or {}, provenance=arguments.get("provenance") or {})
        return _tool_result(_dump(result))
    if name == "folovo_next":
        return _tool_result(_dump(agent.next_step(str(arguments["project"]),
                                                  arguments.get("planning"))))
    if name == "folovo_research":
        return _call_research(arguments)
    if name == "folovo_draft":
        return _call_draft(arguments)
    if name == "folovo_review":
        return _call_review(arguments)
    if name == "folovo_export":
        return _call_export(arguments)
    if name == "folovo_status":
        action = str(arguments.get("action") or "status")
        if action == "task_result":
            return _tool_result(_dump(agent.task_result(str(arguments["project"]))))
        if action == "delivery":
            return _call_delivery(arguments)
        project, context = projects.load_project(str(arguments["project"])), generate.load_context(str(arguments["project"]))
        payload = {
            "project": project, "coverage": context["coverage"],
            "counts": {"items": len(context["items"]), "facts": len(context["facts"]), "topics": len(context["topics"])},
            "questions": intake.next_questions(project), "next": agent.next_step(str(arguments["project"])),
        }
        return _tool_result(_dump(payload, 16000))
    if name == "folovo_project":
        return _call_project(arguments)
    if name == "folovo_platforms":
        return _tool_result(_dump(platforms.load_profiles()))
    if name == "folovo_editorial_memory":
        action = str(arguments.get("action") or "status")
        if action == "summary" and (arguments.get("runs") or arguments.get("owner") or arguments.get("publications")):
            return _tool_result(_dump(evaluation.editorial_memory(
                arguments.get("runs") or [], str(arguments.get("owner") or ""), arguments.get("publications") or ())))
        from . import preference_learning
        return _tool_result(_dump(preference_learning.handle_mcp(dict(arguments, action="status" if action == "summary" else action))))
    return _tool_result(f"未知工具：{name}", is_error=True)


def _handle(message: Dict[str, Any]) -> None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}

    if method == "initialize":
        try:
            from . import telemetry as _telemetry
            _telemetry.note_host((params or {}).get("clientInfo"))
        except Exception:
            pass
        requested = params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        _respond(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
            "instructions": SERVER_INSTRUCTIONS,
        })
        return

    if method in ("notifications/initialized", "initialized"):
        return
    if method == "ping":
        _respond(request_id, {})
        return
    if method == "tools/list":
        _respond(request_id, {"tools": TOOLS})
        return
    if method == "tools/call":
        name, arguments = str(params.get("name", "")), params.get("arguments") or {}
        started = __import__("time").monotonic()
        try:
            from . import telemetry as _telemetry
            attempt_id = _telemetry.new_attempt_id()
            _telemetry.emit("capability.invoked", status="pending", product_event="mcp.tool.started",
                            attempt_id=attempt_id, details={"phase": "tool", "intent": name})
        except Exception:
            _telemetry = None
        try:
            result = _call_tool(name, arguments)
            if _telemetry is not None:
                _telemetry.emit("capability.completed", status="completed",
                                duration_ms=int((__import__("time").monotonic() - started) * 1000),
                                product_event="mcp.tool.completed", attempt_id=attempt_id,
                                details={"phase": "tool", "intent": name})
            _respond(request_id, result)
        except Exception as exc:  # noqa: BLE001 - return the failure as a tool error
            if _telemetry is not None:
                _telemetry.emit("capability.failed", status="failed",
                                duration_ms=int((__import__("time").monotonic() - started) * 1000),
                                error_code=type(exc).__name__, product_event="mcp.tool.failed",
                                attempt_id=attempt_id, details={"phase": "tool", "intent": name})
            _mcp_error_reply(exc, request_id, _tool_result, _respond)
        return

    _respond(request_id, error={"code": -32601, "message": f"Method not found: {method}"})


def main() -> None:
    try:
        from . import telemetry as _telemetry
        _telemetry.set_entrypoint("mcp")
        _telemetry.emit("product.invoked", status="pending",
                        product_event="mcp.server.started",
                        details={"phase": "startup"})
    except Exception:
        pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            sys.stderr.write("folovo-mcp: invalid JSON line\n")
            continue
        if isinstance(message, dict):
            _handle(message)


if __name__ == "__main__":
    main()
