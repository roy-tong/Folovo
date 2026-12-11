from __future__ import annotations

from typing import Any, Dict, List

from . import adaptive_strategy, intake, projects, research
from .projects import load_project, read_json, read_jsonl
from .review import content_sha256

# 标准 Guided Workflow 与宿主直接调用共用同一状态和质量门。材料充分的
# 润色任务可跳到 draft/review；跳过只发生在生产计划允许时，并记录 open_path。
_OPEN_ACTIONS = {
    "intake": {
        "recommended": [
            {"type": "host_reasoning",
             "goal": "answer_only_missing_questions_from_existing_context"},
        ],
        "acceptance": ["no_question_already_answered_by_host_context"],
    },
    "task_card": {
        "recommended": [
            {"type": "host_reasoning", "goal": "confirm_task_scope_and_constraints"},
        ],
        "decisions": ["confirm_task"],
        "acceptance": ["task_scope_matches_user_goal"],
    },
    "research": {
        "recommended": [
            {"type": "host_search", "goal": "find_official_and_independent_sources"},
            {"type": "host_reasoning",
             "goal": "separate_independent_sources_from_reprints"},
        ],
        "optional": ["accept_gap_with_reason"],
        "acceptance": ["evidence_gate_passed_or_gap_explicitly_accepted"],
    },
    "topics": {
        "recommended": [
            {"type": "host_reasoning", "goal": "identify_original_editorial_angle",
             "context_ref": "research-summary"},
        ],
        "optional": ["generate_alternative_topics"],
        "acceptance": ["topic_has_evidence_and_original_angle"],
    },
    "select_topic": {
        "recommended": [
            {"type": "host_reasoning", "goal": "compare_topic_options_with_user_goal"},
        ],
        "decisions": ["select_topic"],
        "acceptance": ["selected_topic_matches_user_intent"],
    },
    "outline": {
        "recommended": [
            {"type": "host_reasoning", "goal": "structure_argument_with_evidence"},
        ],
        "acceptance": ["each_section_has_evidence_or_explicit_gap"],
    },
    "confirm_outline": {
        "recommended": [
            {"type": "host_reasoning", "goal": "review_outline_before_drafting"},
        ],
        "decisions": ["confirm_outline"],
        "acceptance": ["outline_matches_selected_topic"],
    },
    "draft": {
        "recommended": [
            {"type": "host_reasoning", "goal": "draft_with_user_voice_and_facts"},
        ],
        "acceptance": ["citations_preserved", "numbers_consistent"],
    },
    "review": {
        "recommended": [
            {"type": "host_reasoning", "goal": "repair_issues_before_review_again"},
        ],
        "acceptance": ["quality_gate_passes_before_approval"],
    },
    "revise": {
        "recommended": [
            {"type": "host_reasoning", "goal": "repair_citation_source_platform_issues"},
        ],
        "acceptance": ["failing_platform_issue_resolved"],
    },
    "approve": {
        "recommended": [
            {"type": "host_reasoning", "goal": "confirm_final_draft_with_user"},
        ],
        "decisions": ["approve_draft"],
        "acceptance": ["approved_draft_hash_matches_review"],
    },
    "export": {
        "recommended": [
            {"type": "host_reasoning", "goal": "choose_delivery_format"},
        ],
        "optional": ["produce_deck"],
        "acceptance": ["export_matches_approved_platform"],
    },
    "done": {
        "optional": ["produce_deck"],
        "acceptance": ["deliverable_exported"],
    },
}


def _draft_next_step(project_id: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    project = load_project(project_id)
    review = read_json(project_id, "reviews/R1.json", {})
    if not review or not projects.is_current_dependency(project, review):
        return {
            "stage": "review", "project_id": project_id,
            "next_tool": "folovo_review", "next_args": {"action": "review"},
            "requires_user_confirmation": False,
            "message": "跑质量门，展示引用/数字/来源/平台问题。",
            "next_command": f"folovo review {project_id} D1",
        }
    if review.get("content_sha256") != content_sha256(draft.get("markdown") or ""):
        return {
            "stage": "review", "project_id": project_id,
            "next_tool": "folovo_review", "next_args": {"action": "review"},
            "requires_user_confirmation": False,
            "message": "草稿在审查后被修改（或审查记录来自旧版本），原质量门已失效；先重新 review。",
            "next_command": f"folovo review {project_id} D1",
        }
    if review.get("verdict") == "FAIL":
        failing = [result.get("platform") for result in (review.get("checks", {}).get("platforms") or [])
                   if result.get("verdict") == "FAIL"]
        target = failing[0] if failing else (load_project(project_id).get("primary_platform") or "wechat")
        return {
            "stage": "revise", "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "draft"},
            "requires_user_confirmation": False,
            "message": "质量门 FAIL；先修引用/来源/平台问题，再重新 review。",
            "issues": review.get("issues", []),
            "next_command": f"folovo draft {project_id} --platform {target}",
        }
    if draft.get("status") != "approved":
        return {
            "stage": "approve", "project_id": project_id,
            "next_tool": None, "requires_user_confirmation": True,
            "message": "质量门已过；请让具名用户在终端批准成稿，MCP 不能代批。",
            "verdict": review.get("verdict"),
            "next_command": f"folovo approve {project_id} D1 --actor <name>",
        }
    return {
        "stage": "export", "project_id": project_id,
        "next_tool": "folovo_export", "next_args": {"format": "both"},
        "requires_user_confirmation": False,
        "message": "已批准；导出 Markdown 或 HTML。",
        "next_command": f"folovo export-draft {project_id} D1 --platform wechat --format both",
    }


def _delivery_step(project_id: str, project: Dict[str, Any]) -> Dict[str, Any]:
    from . import delivery
    """After a deck exists, drive coverage -> spine -> request -> check -> ready.

    A project that has never started the delivery loop keeps the existing
    ``done`` step; this only takes over once at least one delivery artefact
    exists. That keeps the old workflow and tests intact.
    """
    if not delivery.delivery_required(project_id).get("required"):
        return {}
    last_deck = project.get("last_deck") or {}
    coverage = read_json(project_id, delivery.COVERAGE_FILE, {}) or {}
    spine = read_json(project_id, delivery.SPINE_FILE, {}) or {}
    request = read_json(project_id, delivery.REQUEST_FILE, {}) or {}
    check = read_json(project_id, delivery.CHECK_FILE, {}) or {}
    state = read_json(project_id, delivery.DELIVERY_FILE, {}) or {}
    if state:
        state = delivery.delivery_state(project_id)
    if not any((coverage, spine, request, check, state)):
        return {}
    if state.get("state") == "accepted":
        return {
            "stage": "done", "project_id": project_id, "delivery_state": "accepted",
            "next_tool": None, "next_command": None, "requires_user_confirmation": False,
            "message": "已记录用户接受此版本。",
        }
    snapshot = (state.get("ready") or {}).get("snapshot") or {}
    old_html = (snapshot.get("html") or {}).get("sha256")
    checked_html = (check.get("artifact") or {}).get("html_sha256")
    stale = state.get("stale_reasons") or []
    needs_new_check = state.get("state") == "rejected" and checked_html == old_html
    if state.get("state") in ("ready_stale", "accepted_stale"):
        checked_source = check.get("source_digest")
        needs_new_check = (
            ("html_changed" in stale and checked_html == old_html)
            or ("content_changed" in stale and checked_source == snapshot.get("content_revision"))
        )
    if needs_new_check:
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "check"},
            "requires_user_confirmation": False,
            "delivery_state": state["state"],
            "message": "请按当前材料修订作品，再提交新的设计检查。",
            "next_command": f"folovo delivery check {project_id} --result <updated-result>",
        }
    if not coverage:
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "coverage"},
            "requires_user_confirmation": False,
            "message": "deck 已生成；先建立内容覆盖清单，标出哪些业务问题已上页面、哪些被省略。",
            "next_command": f"folovo delivery coverage {project_id}",
        }
    if not spine:
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "spine"},
            "requires_user_confirmation": False,
            "message": "覆盖清单已建；下一步生成叙事主线与 page-intent，确认每页为什么存在。",
            "next_command": f"folovo delivery spine {project_id}",
        }
    if not request:
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "request"},
            "requires_user_confirmation": False,
            "message": "主线已建；生成 design-request，把参考、路径、覆盖项交给设计能力。",
            "next_command": f"folovo delivery request {project_id}",
        }
    if not check:
        result_path = ((last_deck.get("manifest") or "")
                       or str(projects.project_dir(project_id) / "exports" / "deck-D1" / "manifest.json"))
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "check"},
            "requires_user_confirmation": False,
            "message": "设计请求已建；检查实际产物是否满足参考、页面意图、覆盖映射和测量。",
            "next_command": f"folovo delivery check {project_id} --result {result_path}",
        }
    if check.get("verdict") != "ready":
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "check"},
            "requires_user_confirmation": False,
            "message": "设计检查未 ready；先修 findings，再重新 check。",
            "findings": check.get("findings") or [],
            "next_command": f"folovo delivery check {project_id} --result <updated-result>",
        }
    if state.get("state") != "ready":
        return {
            "stage": "delivery", "project_id": project_id,
            "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "ready"},
            "requires_user_confirmation": False,
            "message": "覆盖与设计检查都过了；运行 ready，把交付状态从 draft 推到 ready。",
            "next_command": f"folovo delivery ready {project_id}",
        }
    return {
        "stage": "delivery", "project_id": project_id,
        "next_tool": "folovo_status", "next_args": {"action": "delivery", "delivery_action": "accept"},
        "requires_user_confirmation": True,
        "message": "作品已 Ready；等用户接受或拒绝。拒绝会记一条 false Ready。",
        "delivery_state": state.get("state"),
        "next_command": f"folovo delivery accept {project_id} --actor <user>",
    }


#: Legacy fine-grained names map onto the 12-tool MCP surface. ``next_args``
#: is the payload the host must send with ``next_tool``; ``legacy_next_tool``
#: keeps the old name visible for existing logs and CLI commands.
_NEXT_TOOL_MAP = {
    "folovo_answer": ("folovo_draft", {"action": "answer"}),
    "folovo_task_card": ("folovo_draft", {"action": "task_card"}),
    "folovo_topics": ("folovo_draft", {"action": "topics"}),
    "folovo_select_topic": ("folovo_draft", {"action": "select_topic"}),
    "folovo_outline": ("folovo_draft", {"action": "outline"}),
    "folovo_confirm_outline": ("folovo_draft", {"action": "confirm_outline"}),
    "folovo_search_plan": ("folovo_research", {"action": "search_plan"}),
    "folovo_deck": ("folovo_export", {"format": "deck"}),
    "folovo_delivery": ("folovo_status", {"action": "delivery"}),
}

_DEFAULT_NEXT_ARGS = {
    "folovo_research": {"action": "run"},
    "folovo_draft": {"action": "draft"},
    "folovo_review": {"action": "review"},
    "folovo_export": {"format": "md"},
}


def _normalize_step(step: Dict[str, Any]) -> Dict[str, Any]:
    """Make every ``next_tool`` one of the 12 tools exposed by ``tools/list``."""
    if not step:
        return step
    tool = step.get("next_tool")
    if tool in _NEXT_TOOL_MAP:
        mapped, args = _NEXT_TOOL_MAP[tool]
        step["legacy_next_tool"] = tool
        step["next_tool"] = mapped
        step["next_args"] = ({"action": "delivery", "delivery_action": step.get("action")}
                             if tool == "folovo_delivery" and step.get("action")
                             else dict(args))
    elif tool in _DEFAULT_NEXT_ARGS:
        step.setdefault("next_args", dict(_DEFAULT_NEXT_ARGS[tool]))
    optional = step.get("optional_next_tool")
    if optional in _NEXT_TOOL_MAP:
        mapped, args = _NEXT_TOOL_MAP[optional]
        step["optional_legacy_next_tool"] = optional
        step["optional_next_tool"] = mapped
        step["optional_next_args"] = dict(args)
    return step


def _next_step(project_id: str) -> Dict[str, Any]:
    """Return the single next action for the standard Guided Workflow."""
    return _normalize_step(_next_step_raw(project_id))


def _next_step_raw(project_id: str) -> Dict[str, Any]:
    """Raw Guided Workflow step; ``_next_step`` normalizes the tool surface."""
    project = load_project(project_id)
    status = project.get("status", "created")
    intake_state = (project.get("intake") or {}).get("status", "open")

    # 一旦 deck 和 delivery 产物都存在，下一步就是交付闭环，而不是继续找导出入口。
    if (project.get("last_deck") or {}).get("html"):
        delivery_step = _delivery_step(project_id, project)
        if delivery_step:
            return delivery_step

    if status == "exported":
        last_deck = project.get("last_deck") or {}
        if last_deck.get("html"):
            delivery_step = _delivery_step(project_id, project)
            if delivery_step:
                return delivery_step
        step = {
            "stage": "done",
            "project_id": project_id,
            "next_tool": None,
            "requires_user_confirmation": False,
            "message": "项目已导出；如需演示稿，可运行 folovo deck（可选，不影响成稿）。",
            "next_command": None,
        }
        if last_deck.get("html"):
            step["deck_html"] = last_deck["html"]
            step["deck_renderer"] = last_deck.get("renderer")
            step["delivery_hint"] = "如需把 deck 交付给用户，先跑 folovo delivery coverage。"
        else:
            step["optional_next_tool"] = "folovo_export"
            step["optional_next_args"] = {"format": "deck"}
            step["optional_next_command"] = f"folovo deck {project_id} D1"
        return step

    if intake_state != "confirmed":
        questions = intake.next_questions(project)
        if questions:
            return {
                "stage": "intake",
                "project_id": project_id,
                "next_tool": "folovo_draft", "next_args": {"action": "answer"},
                "requires_user_confirmation": False,
                "message": "先问用户这几个问题（一次最多 3 个），解释为什么问，并给默认/示例。",
                "question_cards": questions,
                "next_command": f"folovo answer {project_id} <question_id> --value <value>",
            }
        card = intake.build_task_card(project)
        return {
            "stage": "task_card",
            "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "task_card"},
            "requires_user_confirmation": True,
            "message": "把任务卡给用户确认；确认后才进入研究。",
            "task_card": card,
            "next_command": f"folovo confirm-task {project_id}",
        }

    draft = read_json(project_id, "drafts/D1.json", {})
    if draft and projects.is_current_dependency(project, draft):
        return _draft_next_step(project_id, draft)
    if project.get("intent") == "polish" and (project.get("seed") or {}).get("text"):
        return {
            "stage": "draft", "project_id": project_id,
            "next_tool": "folovo_apply", "requires_user_confirmation": False,
            "message": "已有原文；由宿主直接提交润色稿，不重新研究、选题或生成大纲。",
            "next_command": f"folovo apply {project_id} draft --file <host-draft.json>",
        }

    items = read_jsonl(project_id, "items.jsonl")
    if project.get("intent") != "polish" and not items:
        return {
            "stage": "research",
            "project_id": project_id,
            "next_tool": "folovo_research", "next_args": {"action": "run"},
            "requires_user_confirmation": False,
            "message": "先跑一次 preview 给用户看 5–10 条发现和缺口；再用宿主搜索补 URL，最后完整研究。",
            "next_command": f"folovo research {project_id} --preview",
        }

    topics = [topic for topic in read_json(project_id, "topics.json", [])
              if projects.is_current_dependency(project, topic)]
    if project.get("intent") != "polish" and not topics:
        evidence_gate = research.gate(project_id)
        if evidence_gate["blocked"]:
            return {
                "stage": "research",
                "project_id": project_id,
                "next_tool": "folovo_research", "next_args": {"action": "search_plan"},
                "requires_user_confirmation": False,
                "message": (
                    "证据还不够进选题："
                    + "；".join(evidence_gate["blockers"])
                    + "。先用 search-plan 拿查询，把 3–8 个 URL 交给 add-sources；"
                    + "如果你确认接受缺口，运行 accept-gap 并写明原因。"
                ),
                "gaps": evidence_gate["blockers"],
                "gate": evidence_gate,
                "next_command": f"folovo search-plan {project_id}",
                "escape_command": f"folovo accept-gap {project_id} --note '<为什么可以接受这些缺口>'",
            }
        step = {
            "stage": "topics",
            "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "topics"},
            "requires_user_confirmation": False,
            "message": "生成 3–5 个选题卡，给用户选择；不要替用户选。",
            "next_command": f"folovo topics {project_id}",
        }
        if evidence_gate["accepted"] and evidence_gate["blockers"]:
            step["accepted_gaps"] = evidence_gate["blockers"]
            step["accepted_note"] = evidence_gate["accepted_note"]
        return step

    from . import modes
    gate = modes.gate_policy(project.get("mode") or "copilot",
                             editorial_risk=(project.get("constraints") or {}).get("editorial_risk", "standard"))

    selected = project.get("selected_topic_id")
    if project.get("intent") != "polish" and not selected:
        return {
            "stage": "select_topic",
            "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "select_topic"},
            "requires_user_confirmation": gate["topic"],
            "mode": gate["mode"],
            "auto_confirm_allowed": not gate["topic"],
            "message": ("让用户确认选题，再生成大纲。" if gate["topic"]
                        else "按已确认的目标选择选题，再生成大纲。"),
            "topic_ids": [topic.get("id") for topic in topics],
            "next_command": f"folovo select-topic {project_id} <topic_id>",
        }

    outline = read_json(project_id, "outlines/O1.json", {})
    if outline and not projects.is_current_dependency(project, outline):
        outline = {}
    if project.get("intent") != "polish" and not outline:
        return {
            "stage": "outline",
            "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "outline"},
            "requires_user_confirmation": False,
            "message": "按选中的选题生成大纲，展示每节证据和字数。",
            "next_command": f"folovo outline {project_id}",
        }
    if project.get("intent") != "polish" and outline.get("status") != "confirmed":
        return {
            "stage": "confirm_outline",
            "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "confirm_outline"},
            "requires_user_confirmation": gate["outline"],
            "mode": gate["mode"],
            "auto_confirm_allowed": not gate["outline"],
            "message": ("让用户确认大纲，再写稿。" if gate["outline"]
                        else "按已确认的任务和证据核对大纲，再写稿。"),
            "outline_id": outline.get("id", "O1"),
            "next_command": f"folovo confirm-outline {project_id} {outline.get('id', 'O1')}",
        }

    if not draft:
        return {
            "stage": "draft", "project_id": project_id,
            "next_tool": "folovo_draft", "next_args": {"action": "draft"},
            "requires_user_confirmation": False,
            "message": "按目标平台生成 canonical 草稿和变体。",
            "next_command": f"folovo draft {project_id} --platform wechat,xiaohongshu",
        }
    return _draft_next_step(project_id, draft)


def task_result(project_id: str) -> Dict[str, Any]:
    """Project workflow progress without initiating planning or production."""
    step = _next_step(project_id)
    project = load_project(project_id)
    stage = step["stage"]
    decision = bool(step.get("requires_user_confirmation") or step.get("question_cards"))
    observation = step["message"]
    completed = []
    evidence = []
    missing = []
    actions = []
    scope = "article"
    if (project.get("last_deck") or {}).get("html"):
        from . import delivery
        if delivery.delivery_required(project_id)["required"]:
            scope = "deck"
    command = step.get("next_command")
    tool = step.get("next_tool")

    if (project.get("intake") or {}).get("status") == "confirmed":
        completed.append("已确认任务范围")
    if project.get("status") == "exported":
        completed.append("已导出成稿")
    if (project.get("last_deck") or {}).get("html"):
        completed.append("已生成演示稿")
    if step.get("delivery_state") == "accepted":
        state = delivery.delivery_state(project_id)
        acceptance = state.get("acceptance") or {}
        if (state.get("state") == "accepted" and acceptance.get("actor")
                and acceptance.get("artifact_sha256")):
            evidence.append(delivery.DELIVERY_FILE)
            completed.append("已记录具名验收")
        if not evidence or acceptance.get("exception"):
            missing.append({"code": "standard_acceptance_missing", "scope": scope,
                            "detail": "当前版本仍需按交付标准验收。", "blocking": True})
            observation = missing[-1]["detail"]
            command, tool = f"folovo delivery coverage {project_id}", "folovo_delivery"
    if stage == "done" and scope == "deck" and step.get("delivery_state") != "accepted":
        observation = "演示稿还需要完成交付检查和验收。"
        missing.append({"code": "deck_delivery_pending", "scope": scope,
                        "detail": observation, "blocking": True})
        if (project.get("last_deck") or {}).get("html"):
            command, tool = f"folovo delivery coverage {project_id}", "folovo_delivery"
        else:
            command, tool = f"folovo deck {project_id} D1", "folovo_deck"
    if step.get("gaps"):
        missing.append({"code": "research_evidence_missing", "scope": "research",
                        "detail": "；".join(step["gaps"]), "blocking": True})
    if step.get("delivery_state") in ("ready_stale", "accepted_stale", "rejected"):
        completed.append("有待修订的演示稿")
        missing.append({"code": step["delivery_state"], "scope": scope,
                        "detail": observation, "blocking": True})
    if command:
        actions.append({"kind": "command", "description": observation, "command": command,
                        "requires_user": decision, "scope": scope})
        if tool:
            actions[0]["capability"] = tool

    status = "running"
    if decision:
        status = "needs_decision"
    elif stage == "done" and not missing:
        status = "completed"
    elif completed:
        status = "partial_result"
    elif stage == "research" and step.get("gaps"):
        status = "waiting_external"
    return {
        "schema": "ovo.task-result/1", "product": "folovo", "task_id": project_id,
        "status": status, "completed": completed, "observations": [observation],
        "evidence_refs": evidence, "missing_conditions": missing, "next_actions": actions,
        "user_decision_required": decision, "resume_ref": f"folovo next {project_id}",
    }


def next_step(project_id: str, planning=None) -> Dict[str, Any]:
    """Return the standard next action plus host-facing open actions.

    `next_tool` / `next_command` remain the Guided Workflow contract.
    `recommended_actions` and `optional_actions` tell a capable host agent what
    problem to solve; OVO still enforces required dependencies and human gates.
    """
    step = _next_step(project_id)
    stage = str(step.get("stage") or "")
    step.setdefault("state", "done" if stage == "done" else "in_progress")
    open_actions = _OPEN_ACTIONS.get(stage) or {}
    step.setdefault("recommended_actions", open_actions.get("recommended", []))
    step.setdefault("optional_actions", open_actions.get("optional", []))
    step.setdefault("required_user_decisions", open_actions.get("decisions", []))
    step.setdefault("acceptance", open_actions.get("acceptance", []))
    step.setdefault("production_plan", _production_plan(project_id, stage))
    path = projects.project_dir(project_id) / "strategy.sqlite3"
    step["strategy_entry"] = {"tool": "folovo_next", "arguments": {"project": project_id, "planning": {}}}
    if planning is not None or adaptive_strategy.registered(path, project_id):
        def snapshot():
            project = load_project(project_id)
            options = {}
            for name, policy in _OPEN_ACTIONS.items():
                for action in policy.get("recommended", []):
                    options[action["goal"]] = dict(stage=name, eligible=name == stage, type=action["type"])
                for key in policy.get("optional", []):
                    options[name + "." + key] = dict(stage=name, eligible=name == stage, type="optional")
            if step.get("next_tool"):
                options[step["next_tool"]] = dict(stage=stage, eligible=True, type="workflow",
                    requires_confirmation=step.get("requires_user_confirmation"), goal=step["message"])
            for topic in read_json(project_id, "topics.json", []):
                if topic.get("id") and projects.is_current_dependency(project, topic):
                    options["compare:" + str(topic["id"])] = dict(stage="select_topic", eligible=stage == "select_topic",
                        type="compare_topic", goal=topic.get("title"), requires_confirmation=True)
            sources = read_jsonl(project_id, "sources.jsonl")
            for row in sources:
                ref = row.get("source_id") or row.get("url")
                if ref:
                    options["verify:" + str(ref)] = dict(stage="research", eligible=stage == "research",
                        type="source_review", goal=row.get("title") or ref)
            facts = dict(project=project, stage=stage, workflow=step.get("next_tool"),
                         gate=step.get("gate"), questions=step.get("question_cards"),
                         dependencies=adaptive_strategy.fingerprint([
                             sources, read_jsonl(project_id, "items.jsonl"), read_jsonl(project_id, "facts.jsonl"),
                             read_json(project_id, "topics.json", []), read_json(project_id, "coverage.json", {}),
                             read_json(project_id, "drafts/D1.json", {}), read_json(project_id, "reviews/R1.json", {})]))
            return facts, options
        decision = adaptive_strategy.decide(path, project_id, snapshot, planning)
        step["strategy"] = decision
        step["workflow_gate"] = {k: step.get(k) for k in (
            "next_tool", "next_args", "next_command", "requires_user_confirmation")}
        if decision["status"] == "plan":
            if step.get("next_tool") not in decision["current_choices"]:
                step.update(next_tool=None, next_command=None, message=decision["plan"]["reason"])
            step["recommended_actions"] = [dict(decision["request"]["catalog"][k], choice=k)
                                           for k in decision["current_choices"]]
        elif decision["request"]["revision"] or decision["plan"]:
            step["recommended_actions"] = []
            step["next_tool"] = None
            step["next_command"] = None
            step["message"] = (decision["plan"] or {}).get("reason") or "材料或时间窗已变化，请宿主重新选择。"
    return step


# 状态机用的阶段名与生产计划里的阶段名不是一套；这里显式对齐，避免猜。
_STAGE_TO_PLAN = {
    "task_card": "intake",
    "select_topic": "topics",
    "confirm_outline": "outline",
    "revise": "review",
    "approve": "review",
    "deck": "deck",
}


def _production_plan(project_id: str, stage: str) -> Dict[str, Any]:
    """这一步在当前生产意图下是不是必做项。

    生产计划决定哪些阶段可省略；已有有效草稿会直接进入核查，润色任务从
    已有原文直接提交草稿。实际省略的可选阶段写入项目的 open_path。
    """
    from . import routing

    plan = routing.summary(load_project(project_id))
    plan_stage = _STAGE_TO_PLAN.get(stage, stage)
    optional = plan_stage in (plan.get("optional_stages") or [])
    plan["current_stage"] = plan_stage
    plan["stage_optional"] = optional
    plan["advisory"] = True
    if optional:
        plan["note"] = (
            f"「{plan.get('label')}」不要求 {plan_stage}；已有材料会直接进入所需环节，"
            f"省略记录见 open_path；必做顺序是 {' → '.join(plan.get('required_stages') or [])}")
    return plan
