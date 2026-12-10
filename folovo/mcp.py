from __future__ import annotations

import json
import re
import sys
from typing import Any, Dict, List, Optional

from . import __version__, agent, deck, delivery, evaluation, exporting, generate, ingest, intake, platforms, projects, research, review as review_mod, store
from .feeds import describe as describe_feeds
from .pipeline import load_run, run_sweep
from .sources import FEEDS, SOURCE_REGISTRY

SERVER_NAME = "folovo"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}
SERVER_INSTRUCTIONS = (
    "Folovo (OVO Lab, content production) exposes the Signal engine: keyword-driven "
    "multi-source collection, normalization, deduplication, ranking, and a local SQLite time series. "
    "Call folovo when the user provides a keyword, industry, company, or topic. "
    "Sources: AIHOT (Chinese curated AI news and events), AI News Radar (24k+ archive, "
    "mixed Chinese/English), Chinese and English RSS feeds, arXiv, and Hacker News. "
    "The tool normalizes items, deduplicates near-identical titles, ranks by keyword "
    "relevance and freshness, and writes a Markdown brief plus items.jsonl. "
    "Agent-native control: after every user action call folovo_next and follow its next_tool/next_command; do not hardcode the workflow. Use folovo_context for known task context and folovo_apply for host-produced semantic stages. Existing sufficient material may enter directly at the needed stage; polish skips research/topics/outline. "
    "The full article workflow remains folovo_start -> intake/task confirmation -> research -> topics -> outline -> draft -> review -> approve -> export; folovo_deck is optional. Creative deck input is a host-designed free-form response, not fixed component pages. "
    "Scenario entries: direct-polish uses folovo_start with intent=polish, then folovo_confirm_task, folovo_apply and folovo_next; open-host-collaboration uses folovo_context, folovo_apply and folovo_next; creative-deck-delivery uses folovo_deck with tier=creative and host creative input. Folovo is early preview, L2/L3 acceptance has not passed, and it is not delegated. Creative delivery is static HTML only, with no PPTX and visual QA pending. "
    "Human gates follow the project mode: copilot asks the user to select the topic and confirm the outline; delegated and managed let the host confirm those two steps from the stated goal, while the task card and final draft always require explicit human approval. Never auto-approve a draft. "
    "Evaluation entries: CLI folovo evaluation prepare|submit|reveal|adopt|report; MCP folovo_evaluation_prepare, folovo_evaluation_submit, folovo_evaluation_reveal, folovo_evaluation_adopt and folovo_evaluation_report. Blind evaluation requires an actual independent human reviewer and stays not_run until locked pre-reveal reviews are supplied; the producing agent must never self-certify review or adoption. "
    "Ask at most 3 questions per turn, explain why, offer defaults/examples, and record assumptions. For discovery, prefer host-agent search: call folovo_search_plan, use the host's WebSearch/WebFetch, then folovo_add_sources; a paid search API is only a headless fallback. "
    "Platform variants may change structure/length/tone but never facts, numbers or quotes. "
    "Sweep tools remain available for standalone collection. "
    "Always cite original links; rank_score is a relative ordering score, not credibility."
)

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "folovo_sweep",
        "description": (
            "Run one keyword-driven sweep across AIHOT, AI News Radar, Chinese/English RSS, "
            "arXiv and Hacker News. Returns a Chinese Markdown brief, the run directory, and counts. "
            "Use this whenever the user gives a keyword or topic to research."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词；多个词用逗号、顿号或分号分隔"},
                "days": {"type": "integer", "default": 7, "minimum": 1, "maximum": 90},
                "limit": {"type": "integer", "default": 60, "minimum": 1, "maximum": 200},
                "sources": {
                    "type": "string",
                    "default": "auto",
                    "description": "auto/all/zh 或逗号分隔：aihot,reports,radar,rss,arxiv,hn",
                },
                "en": {"type": "string", "description": "arXiv / Hacker News 的英文别名"},
                "feeds": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "追加的自定义 RSS/Atom feed",
                },
                "profiles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "feed profile：rsshub / wechat / local / all",
                },
                "db": {"type": "string", "description": "SQLite 路径；默认 ~/.folovo/folovo.db"},
                "no_db": {"type": "boolean", "default": False, "description": "不写入 SQLite"},
                "out": {"type": "string", "default": "./runs", "description": "运行目录"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "folovo_sources",
        "description": "List available sources, default RSS feeds, feed profiles, and access notes.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "folovo_history",
        "description": "List persisted sweep runs from the local SQLite database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "只看这个关键词"},
                "days": {"type": "integer", "default": 30, "minimum": 1, "maximum": 365},
                "limit": {"type": "integer", "default": 50, "minimum": 1, "maximum": 200},
                "db": {"type": "string", "description": "SQLite 路径"},
            },
        },
    },
    {
        "name": "folovo_trend",
        "description": "Show daily seen/new item counts for a query from the local SQLite database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词"},
                "days": {"type": "integer", "default": 30, "minimum": 1, "maximum": 365},
                "db": {"type": "string", "description": "SQLite 路径"},
            },
            "required": ["query"],
        },
    },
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
        "name": "folovo_context",
        "description": "Apply bounded host context. Schema /2 accepts sequential operations [{op: patch|replace|remove, path, value}] on whitelisted JSON-pointer-like paths; remove omits value. Only effective changes increment host_context_revision and invalidate dependent outputs. Legacy /1 remains accepted.",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"}, "context": {"type": "object"}},
            "required": ["project", "context"]},
    },
    {
        "name": "folovo_apply",
        "description": "Submit a host-generated semantic result for seed_analyze, topics, outline, draft or platform_adapt. Echo the prompt pack host_context_revision in response; omission means revision 0 and is rejected by newer projects. Normal validation and human gates still apply.",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"},
            "stage": {"type": "string", "enum": ["seed_analyze", "topics", "outline", "draft", "platform_adapt"]},
            "response": {"type": "object"}, "provenance": {"type": "object"}},
            "required": ["project", "stage", "response"]},
    },
    {
        "name": "folovo_next",
        "description": "Agent-native control surface: return the single next action, whether it needs user confirmation, question cards or next command. Call after every user action instead of hardcoding the workflow.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}, "planning": {"type": "object"}}, "required": ["project"]},
    },
    {
        "name": "folovo_mode",
        "description": "Read or set the collaboration mode: copilot, delegated or managed. The mode changes who confirms the topic and outline only; evidence, platform, number and final-approval gates do not change.",
        "inputSchema": {"type": "object", "properties": {
            "project": {"type": "string"},
            "mode": {"type": "string", "enum": ["copilot", "delegated", "managed"]}},
            "required": ["project"]},
    },
    {
        "name": "folovo_watch",
        "description": "Create, inspect, run, pause or resume an explicit due-project watch. Run only reports due projects and the next action; it does not generate content or launch a daemon.",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["create", "status", "run", "pause", "resume"]},
            "project": {"type": "string"},
            "interval_hours": {"type": "number"},
            "by": {"type": "string"},
            "now": {"type": "string", "description": "timezone-aware ISO timestamp for tests"}},
            "required": ["action"]},
    },
    {
        "name": "folovo_profile",
        "description": "Report which install profile is present (core, professional, creative) and whether a required profile is met. Detection only; it does not prove a deck passed review.",
        "inputSchema": {"type": "object", "properties": {
            "require": {"type": "string", "enum": ["core", "professional", "creative"]}}},
    },
    {
        "name": "folovo_intake",
        "description": "Return the next up to 3 question cards for a project.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
    },
    {
        "name": "folovo_answer",
        "description": "Record an answer and return next questions or task card.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "question_id": {"type": "string"}, "value": {"type": "string"}},
            "required": ["project", "question_id", "value"],
        },
    },
    {
        "name": "folovo_task_card",
        "description": "Show the task card (seed, platform, audience, length, assumptions).",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
    },
    {
        "name": "folovo_confirm_task",
        "description": "Confirm the task card and allow research. Human gate.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
    },
    {
        "name": "folovo_research",
        "description": "Expand research and build the evidence ledger. Use preview=true for a quick scan.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "preview": {"type": "boolean", "default": False},
                "sources": {"type": "string", "default": "auto"},
                "days": {"type": "integer", "default": 30},
                "max_items": {"type": "integer", "default": 60},
                "add_urls": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_search_plan",
        "description": "Return host-agent search queries. Use the host WebSearch/WebFetch, not a paid search API. Pass found URLs to folovo_add_sources.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "limit": {"type": "integer", "default": 8}},
            "required": ["project"],
        },
    },
    {
        "name": "folovo_add_sources",
        "description": "Add one or more URLs found by host search as evidence, then recompute facts/coverage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "urls": {"type": "array", "items": {"type": "string"}},
                "kind": {"type": "string", "enum": ["web_article", "official", "media", "community"], "default": "web_article"},
            },
            "required": ["project", "urls"],
        },
    },
    {
        "name": "folovo_accept_gap",
        "description": "Explicitly accept evidence gaps with a reason so topic generation can proceed. Gaps stay visible in coverage and review.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "note": {"type": "string"}},
            "required": ["project"],
        },
    },
    {
        "name": "folovo_topics",
        "description": "Generate 3-5 evidence-grounded topic candidates.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "count": {"type": "integer", "default": 5}, "no_model": {"type": "boolean", "default": False}},
            "required": ["project"],
        },
    },
    {
        "name": "folovo_select_topic",
        "description": "Select a topic. Human gate.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}, "topic_id": {"type": "string"}}, "required": ["project", "topic_id"]},
    },
    {
        "name": "folovo_outline",
        "description": "Generate an outline from the selected topic.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "topic": {"type": "string"}, "sections": {"type": "integer", "default": 5}, "no_model": {"type": "boolean", "default": False}},
            "required": ["project"],
        },
    },
    {
        "name": "folovo_confirm_outline",
        "description": "Confirm an outline. Human gate.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}, "outline_id": {"type": "string", "default": "O1"}}, "required": ["project"]},
    },
    {
        "name": "folovo_draft",
        "description": "Generate a canonical draft and platform variants.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "outline": {"type": "string", "default": "O1"},
                "platforms": {"type": "array", "items": {"type": "string"}},
                "no_model": {"type": "boolean", "default": False}
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_review",
        "description": "Run citation, number, source-diversity and platform-fit checks.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}, "draft_id": {"type": "string", "default": "D1"}}, "required": ["project"]},
    },
    {
        "name": "folovo_approve",
        "description": "Human approval gate. MCP never approves: ask the named user to run `folovo approve <project> <draft> --actor <name>` in a terminal. This tool only returns that instruction.",
        "inputSchema": {"type": "object", "properties": {"project": {"type": "string"}, "draft_id": {"type": "string", "default": "D1"}}, "required": ["project"]},
    },
    {
        "name": "folovo_export_r2p",
        "description": "Export an approved draft as a research-to-publish handoff package; optionally create r2p source/topic/brief.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "draft_id": {"type": "string", "default": "D1"},
                "platform": {"type": "string"},
                "out": {"type": "string"},
                "workspace": {"type": "string"},
                "run": {"type": "boolean", "default": False}
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_export",
        "description": "Export an approved draft as Markdown, HTML or a shared content artifact.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "draft_id": {"type": "string", "default": "D1"},
                "platform": {"type": "string"},
                "format": {"type": "string", "enum": ["md", "html", "both", "artifact"], "default": "md"},
                "out": {"type": "string"},
                "html_out": {"type": "string"}
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_deck",
        "description": "Export an approved draft as static HTML plus deck brief and speaker notes. Structural/professional tiers use the My Voice Document Renderer; creative tier accepts host-authored free-form HTML and keeps it pending_visual_qa. The result includes layout_audit and deck_review (ovo.deck-review/1) for measured layout, narrative and boundary checks; error-level creative findings require an audit_acknowledgement. Requires My Voice Creative Direction for creative planning; no PPTX. Optional output, not a human gate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "draft_id": {"type": "string", "default": "D1"},
                "platform": {"type": "string"},
                "out": {"type": "string"},
                "theme": {"type": "string"},
                "render": {"type": "boolean", "default": True},
                "tier": {"type": "string", "enum": ["structural-draft", "professional", "creative"]},
                "creative": {"type": "object", "description": "host creative direction and free-form slides"}
            },
            "required": ["project"],
        },
    },
    {
        "name": "folovo_delivery",
        "description": "Professional delivery loop: coverage, narrative spine, production path, design request/check, Ready/Accepted and false-Ready. Actions: coverage, coverage-check, spine, path, request, check, status, ready, accept, false-ready.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["coverage", "coverage-check", "spine", "path", "request", "check", "measure", "pdf-check", "status", "ready", "accept", "false-ready"]},
                "project": {"type": "string"},
                "profile": {"type": "string", "default": "bp-investor"},
                "gold": {"type": "string", "description": "独立 coverage-gold JSON"},
                "references": {"type": "string", "description": "参考 JSON；必须带 analysis/use"},
                "result": {"type": "string", "description": "design-result / deck manifest JSON"},
                "html": {"type": "string", "description": "HTML for action=measure"},
                "chrome": {"type": "string", "description": "optional Chrome binary"},
                "measure": {"type": "boolean", "description": "action=check: measure HTML with headless Chrome"},
                "pdf": {"type": "string", "description": "PDF for action=pdf-check"},
                "expect_pages": {"type": "integer", "description": "expected page count for pdf-check"},
                "design_check": {"type": "string"},
                "actor": {"type": "string"},
                "reject": {"type": "boolean"},
                "reason": {"type": "string"},
                "artifact": {"type": "string"},
                "modified": {"type": "boolean", "description": "action=accept: user changed the artifact"},
                "exception": {"type": "boolean", "description": "action=accept: explicit human exception, requires reason"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "folovo_status",
        "description": "Show project status, evidence coverage and next step.",
        "inputSchema": {
            "type": "object", "required": ["project"],
            "properties": {
                "project": {"type": "string"},
                "task_result": {"type": "boolean", "description": "Return the shared OVO task result only."},
            },
        },
    },
    {
        "name": "folovo_platforms",
        "description": "List platform profiles.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "folovo_read_run",
        "description": "Read a previous sweep's brief and manifest by run directory.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_dir": {"type": "string", "description": "sweep 返回的运行目录"}},
            "required": ["run_dir"],
        },
    },
    {
        "name": "folovo_evaluation_prepare",
        "description": "Prepare opaque packets from separate authorized original path and blinded review_path files. No review or adoption is inferred.",
        "inputSchema": {"type": "object", "properties": {
            "candidates": {"type": "array", "minItems": 1, "items": {"type": "object", "properties": {
                "path": {"type": "string"}, "review_path": {"type": "string"},
            }, "required": ["path", "review_path"]}},
            "out": {"type": "string"}, "title": {"type": "string"},
            "rubric": {"type": "object"}, "visual_required": {"type": "boolean", "default": True},
        }, "required": ["candidates", "out"]},
    },
    {
        "name": "folovo_evaluation_submit",
        "description": "Lock a complete independent human review before reveal. The producing agent cannot self-certify.",
        "inputSchema": {"type": "object", "properties": {
            "run": {"type": "string"}, "review": {"type": "object"},
        }, "required": ["run", "review"]},
    },
    {
        "name": "folovo_evaluation_reveal",
        "description": "Verify packets, sources, private mapping and locked reviews, then reveal candidate identity and scores.",
        "inputSchema": {"type": "object", "properties": {"run": {"type": "string"}}, "required": ["run"]},
    },
    {
        "name": "folovo_evaluation_adopt",
        "description": "Record actual direct/edit_then_use/rejected adoption. Direct use requires selected-candidate hash equality.",
        "inputSchema": {"type": "object", "properties": {
            "run": {"type": "string"}, "decision": {"type": "string", "enum": list(evaluation.ADOPTION_VALUES)},
            "packet_id": {"type": "string"}, "artifact_path": {"type": "string"},
            "actor": {"type": "string"}, "reason": {"type": "string"},
        }, "required": ["run", "decision", "actor"]},
    },
    {
        "name": "folovo_evaluation_report",
        "description": "Report evaluation and adoption state. Missing results remain not_run/null, never zero or PASS.",
        "inputSchema": {"type": "object", "properties": {"run": {"type": "string"}}, "required": ["run"]},
    },
    {
        "name": "folovo_editorial_memory",
        "description": "Read verified adoption decisions, editorial notes and optional reported publication metrics for one named owner.",
        "inputSchema": {"type": "object", "properties": {
            "runs": {"type": "array", "items": {"type": "string"}},
            "owner": {"type": "string"},
            "publications": {"type": "array", "items": {"type": "string"}},
        }, "required": ["runs", "owner"]},
    },
]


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


def _call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name == "folovo_sweep":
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

    if name == "folovo_sources":
        payload = {
            "sources": SOURCE_REGISTRY,
            "feeds": FEEDS,
            "feed_profiles": describe_feeds(),
            "note": "中文覆盖：AIHOT + AI News Radar + 中文 RSS；RSSHub/公众号用 profiles 追加。",
        }
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))

    if name == "folovo_history":
        rows = store.history(
            db_path=arguments.get("db") or None,
            query=arguments.get("query") or None,
            days=int(arguments.get("days", 30) or 30),
            limit=int(arguments.get("limit", 50) or 50),
        )
        return _tool_result(json.dumps(rows, ensure_ascii=False, indent=2))

    if name == "folovo_trend":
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
        payload = {"project": project, "questions": intake.next_questions(project), "task_card": intake.build_task_card(project)}
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))

    if name == "folovo_context":
        from . import host_context
        result = host_context.apply_to_project(
            str(arguments["project"]), arguments.get("context") or {})
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_apply":
        result = generate.apply_response(
            str(arguments["project"]), str(arguments["stage"]),
            arguments.get("response") or {}, provenance=arguments.get("provenance") or {})
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_next":
        return _tool_result(json.dumps(agent.next_step(str(arguments["project"]), arguments.get("planning")), ensure_ascii=False, indent=2))

    if name == "folovo_mode":
        from . import modes
        payload = modes.apply(str(arguments["project"]), str(arguments.get("mode") or ""))
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))

    if name == "folovo_watch":
        from . import watch
        action = str(arguments.get("action") or "")
        project = str(arguments.get("project") or "")
        now = arguments.get("now")
        if action == "create":
            row = watch.create(
                project,
                interval_hours=float(arguments.get("interval_hours") or 24),
                by=str(arguments.get("by") or ""),
                now=now,
            )
        elif action == "status":
            row = watch.status(project, now=now)
        elif action == "run":
            row = {"runs": watch.run(project, now=now)}
        elif action in ("pause", "resume"):
            row = watch.pause(project, paused=action == "pause")
        else:
            raise ValueError("unknown watch action")
        return _tool_result(json.dumps(row, ensure_ascii=False, indent=2))

    if name == "folovo_profile":
        from . import profile
        payload = profile.detect()
        required = str(arguments.get("require") or "core")
        payload["required"] = required
        payload["meets_required"] = profile.meets(required, payload)
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))

    if name == "folovo_intake":
        project = projects.load_project(str(arguments["project"]))
        return _tool_result(json.dumps({"questions": intake.next_questions(project), "task_card": intake.build_task_card(project)}, ensure_ascii=False, indent=2))

    if name == "folovo_answer":
        result = intake.record_answer(str(arguments["project"]), str(arguments["question_id"]), str(arguments["value"]))
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_task_card":
        return _tool_result(json.dumps(intake.task_card(str(arguments["project"])), ensure_ascii=False, indent=2))

    if name == "folovo_confirm_task":
        return _tool_result(json.dumps(intake.confirm_task(str(arguments["project"])), ensure_ascii=False, indent=2))

    if name == "folovo_research":
        result = research.run_research(
            str(arguments["project"]),
            preview=bool(arguments.get("preview", False)),
            sources=str(arguments.get("sources", "auto") or "auto"),
            days=int(arguments.get("days", 30) or 30),
            max_items=int(arguments.get("max_items", 60) or 60),
            add_urls=arguments.get("add_urls") or None,
        )
        return _tool_result(json.dumps({"coverage": result["coverage"], "queries": result["queries"], "items": result["items"][:10]}, ensure_ascii=False, indent=2))

    if name == "folovo_search_plan":
        return _tool_result(json.dumps(research.search_plan(str(arguments["project"]), limit=int(arguments.get("limit", 8) or 8)), ensure_ascii=False, indent=2))

    if name == "folovo_add_sources":
        result = research.add_sources(str(arguments["project"]), arguments.get("urls") or [], kind=str(arguments.get("kind") or "web_article"))
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2)[:16000])

    if name == "folovo_accept_gap":
        result = research.accept_gap(str(arguments["project"]), note=str(arguments.get("note") or ""))
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_topics":
        topics = generate.generate_topics(str(arguments["project"]), count=int(arguments.get("count", 5) or 5), use_model=not bool(arguments.get("no_model", False)))
        return _tool_result(json.dumps(topics, ensure_ascii=False, indent=2))

    if name == "folovo_select_topic":
        topic = generate.select_topic(str(arguments["project"]), str(arguments["topic_id"]))
        return _tool_result(json.dumps(topic, ensure_ascii=False, indent=2))

    if name == "folovo_outline":
        outline = generate.generate_outline(
            str(arguments["project"]), topic_id=arguments.get("topic") or None,
            sections=int(arguments.get("sections", 5) or 5), use_model=not bool(arguments.get("no_model", False)),
        )
        return _tool_result(json.dumps(outline, ensure_ascii=False, indent=2))

    if name == "folovo_confirm_outline":
        outline = generate.confirm_outline(str(arguments["project"]), str(arguments.get("outline_id", "O1") or "O1"))
        return _tool_result(json.dumps(outline, ensure_ascii=False, indent=2))

    if name == "folovo_draft":
        result = generate.generate_draft(
            str(arguments["project"]), outline_id=str(arguments.get("outline", "O1") or "O1"),
            platforms=arguments.get("platforms") or None, use_model=not bool(arguments.get("no_model", False)),
        )
        return _tool_result(json.dumps({"draft": result["draft"], "variants": result["variants"]}, ensure_ascii=False, indent=2)[:18000])

    if name == "folovo_review":
        review = review_mod.review_draft(str(arguments["project"]), str(arguments.get("draft_id", "D1") or "D1"))
        return _tool_result(json.dumps(review, ensure_ascii=False, indent=2))

    if name == "folovo_approve":
        project = str(arguments["project"])
        draft_id = str(arguments.get("draft_id", "D1") or "D1")
        return _tool_result(json.dumps({
            "status": "human_confirmation_required", "approved": False,
            "project": project, "draft_id": draft_id,
            "message": "MCP 不能代替本人批准；请让具名用户在终端运行下面的命令。",
            "next_command": f"folovo approve {project} {draft_id} --actor <name>",
        }, ensure_ascii=False, indent=2))

    if name == "folovo_export_r2p":
        result = exporting.export_r2p(
            str(arguments["project"]), str(arguments.get("draft_id", "D1") or "D1"),
            platform=str(arguments.get("platform", "") or ""), out=str(arguments.get("out", "") or ""),
            workspace=str(arguments.get("workspace", "") or ""), run=bool(arguments.get("run", False)),
        )
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2)[:18000])

    if name == "folovo_export":
        results = {}
        fmt = str(arguments.get("format", "md") or "md")
        if fmt == "artifact":
            results = exporting.export_artifact(
                str(arguments["project"]), str(arguments.get("draft_id") or "D1"),
                str(arguments.get("platform") or ""), str(arguments.get("out") or ""))
        if fmt in ("md", "both"):
            results["markdown"] = review_mod.export_draft(
                str(arguments["project"]), str(arguments.get("draft_id", "D1") or "D1"),
                platform=str(arguments.get("platform", "") or ""), out=str(arguments.get("out", "") or ""),
            )
        if fmt in ("html", "both"):
            results["html"] = exporting.export_html(
                str(arguments["project"]), str(arguments.get("draft_id", "D1") or "D1"),
                platform=str(arguments.get("platform", "") or ""), out=str(arguments.get("html_out", "") or ""),
            )
        return _tool_result(json.dumps(results, ensure_ascii=False, indent=2))

    if name == "folovo_deck":
        result = deck.export_deck(
            str(arguments["project"]),
            str(arguments.get("draft_id", "D1") or "D1"),
            platform=str(arguments.get("platform", "") or ""),
            out=str(arguments.get("out", "") or ""),
            theme=str(arguments.get("theme", "") or ""),
            render=bool(arguments.get("render", True)),
            tier=str(arguments.get("tier", "") or ""),
            creative=arguments.get("creative"),
        )
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2)[:18000], is_error=not result.get("ok"))

    if name == "folovo_delivery":
        action = str(arguments.get("action") or "").strip()
        project = str(arguments.get("project") or "").strip()
        if action in ("false-ready", "measure", "pdf-check"):
            if action == "measure":
                result = delivery.measure_html(str(arguments.get("html") or ""), chrome=str(arguments.get("chrome") or ""))
            elif action == "pdf-check":
                result = delivery.check_pdf(str(arguments.get("pdf") or ""), expect_pages=int(arguments.get("expect_pages") or 0))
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
        elif action == "measure":
            result = delivery.measure_html(str(arguments.get("html") or ""), chrome=str(arguments.get("chrome") or ""))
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
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_status":
        if arguments.get("task_result"):
            return _tool_result(json.dumps(agent.task_result(str(arguments["project"])),
                                           ensure_ascii=False, indent=2))
        project = projects.load_project(str(arguments["project"]))
        context = generate.load_context(str(arguments["project"]))
        payload = {
            "project": project,
            "coverage": context["coverage"],
            "counts": {"items": len(context["items"]), "facts": len(context["facts"]), "topics": len(context["topics"])},
            "questions": intake.next_questions(project),
        }
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2)[:16000])

    if name == "folovo_platforms":
        return _tool_result(json.dumps(platforms.load_profiles(), ensure_ascii=False, indent=2))

    if name == "folovo_evaluation_prepare":
        result = evaluation.prepare(
            arguments.get("candidates") or [], str(arguments.get("out") or ""),
            title=str(arguments.get("title") or ""), rubric=arguments.get("rubric") or None,
            visual_required=bool(arguments.get("visual_required", True)),
        )
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_evaluation_submit":
        result = evaluation.submit(str(arguments.get("run") or ""), arguments.get("review") or {})
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_evaluation_reveal":
        result = evaluation.reveal(str(arguments.get("run") or ""))
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_evaluation_adopt":
        result = evaluation.adopt(
            str(arguments.get("run") or ""), str(arguments.get("decision") or ""),
            packet_id=arguments.get("packet_id") or None,
            artifact_path=arguments.get("artifact_path") or None,
            actor=str(arguments.get("actor") or ""), reason=str(arguments.get("reason") or ""),
        )
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_evaluation_report":
        result = evaluation.report(str(arguments.get("run") or ""))
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_editorial_memory":
        result = evaluation.editorial_memory(arguments.get("runs") or [], str(arguments.get("owner") or ""),
                                            arguments.get("publications") or ())
        return _tool_result(json.dumps(result, ensure_ascii=False, indent=2))

    if name == "folovo_read_run":
        run_dir = str(arguments.get("run_dir", "")).strip()
        if not run_dir:
            return _tool_result("run_dir 不能为空", is_error=True)
        data = load_run(run_dir)
        text = data.get("brief", "") or "没有 brief.md"
        manifest = json.dumps(data.get("manifest", {}), ensure_ascii=False, indent=2)
        return _tool_result(text + "\n\n## manifest\n\n```json\n" + manifest + "\n```")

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
        _respond(
            request_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": SERVER_INSTRUCTIONS,
            },
        )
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
        name = str(params.get("name", ""))
        arguments = params.get("arguments") or {}
        started = __import__("time").monotonic()
        try:
            from . import telemetry as _telemetry
            attempt_id = _telemetry.new_attempt_id()
            _telemetry.emit("capability.invoked", status="pending",
                            product_event="mcp.tool.started", attempt_id=attempt_id,
                            details={"phase": "tool", "intent": name})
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
                                error_code=type(exc).__name__,
                                product_event="mcp.tool.failed", attempt_id=attempt_id,
                                details={"phase": "tool", "intent": name})
            _respond(request_id, _tool_result(f"{type(exc).__name__}: {exc}", is_error=True))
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
