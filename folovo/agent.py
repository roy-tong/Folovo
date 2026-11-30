from __future__ import annotations

from typing import Any, Dict, List

from . import intake, projects, research
from .projects import load_project, read_json, read_jsonl
from .review import content_sha256


def next_step(project_id: str) -> Dict[str, Any]:
    """Return the single next action for a host agent.

    This is the agent-native control surface: the host agent should call `next`
    after every user action instead of hardcoding the workflow order.
    """
    project = load_project(project_id)
    status = project.get("status", "created")
    intake_state = (project.get("intake") or {}).get("status", "open")

    if status == "exported":
        last_deck = project.get("last_deck") or {}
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
        else:
            step["optional_next_tool"] = "folovo_deck"
            step["optional_next_command"] = f"folovo deck {project_id} D1"
        return step

    if intake_state != "confirmed":
        questions = intake.next_questions(project)
        if questions:
            return {
                "stage": "intake",
                "project_id": project_id,
                "next_tool": "folovo_answer",
                "requires_user_confirmation": False,
                "message": "先问用户这几个问题（一次最多 3 个），解释为什么问，并给默认/示例。",
                "question_cards": questions,
                "next_command": f"folovo answer {project_id} <question_id> --value <value>",
            }
        card = intake.build_task_card(project)
        return {
            "stage": "task_card",
            "project_id": project_id,
            "next_tool": "folovo_task_card",
            "requires_user_confirmation": True,
            "message": "把任务卡给用户确认；确认后才进入研究。",
            "task_card": card,
            "next_command": f"folovo confirm-task {project_id}",
        }

    items = read_jsonl(project_id, "items.jsonl")
    if not items:
        return {
            "stage": "research",
            "project_id": project_id,
            "next_tool": "folovo_research",
            "requires_user_confirmation": False,
            "message": "先跑一次 preview 给用户看 5–10 条发现和缺口；再用宿主搜索补 URL，最后完整研究。",
            "next_command": f"folovo research {project_id} --preview",
        }

    topics = read_json(project_id, "topics.json", [])
    if not topics:
        evidence_gate = research.gate(project_id)
        if evidence_gate["blocked"]:
            return {
                "stage": "research",
                "project_id": project_id,
                "next_tool": "folovo_search_plan",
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
            "next_tool": "folovo_topics",
            "requires_user_confirmation": False,
            "message": "生成 3–5 个选题卡，给用户选择；不要替用户选。",
            "next_command": f"folovo topics {project_id}",
        }
        if evidence_gate["accepted"] and evidence_gate["blockers"]:
            step["accepted_gaps"] = evidence_gate["blockers"]
            step["accepted_note"] = evidence_gate["accepted_note"]
        return step

    selected = project.get("selected_topic_id")
    if not selected:
        return {
            "stage": "select_topic",
            "project_id": project_id,
            "next_tool": "folovo_select_topic",
            "requires_user_confirmation": True,
            "message": "让用户选一个选题（或修改），确认后再生成大纲。",
            "topic_ids": [topic.get("id") for topic in topics],
            "next_command": f"folovo select-topic {project_id} <topic_id>",
        }

    outline = read_json(project_id, "outlines/O1.json", {})
    if not outline:
        return {
            "stage": "outline",
            "project_id": project_id,
            "next_tool": "folovo_outline",
            "requires_user_confirmation": False,
            "message": "按选中的选题生成大纲，展示每节证据和字数。",
            "next_command": f"folovo outline {project_id}",
        }
    if outline.get("status") != "confirmed":
        return {
            "stage": "confirm_outline",
            "project_id": project_id,
            "next_tool": "folovo_confirm_outline",
            "requires_user_confirmation": True,
            "message": "让用户确认/修改大纲；确认后才写稿。",
            "outline_id": outline.get("id", "O1"),
            "next_command": f"folovo confirm-outline {project_id} {outline.get('id', 'O1')}",
        }

    draft = read_json(project_id, "drafts/D1.json", {})
    if not draft:
        return {
            "stage": "draft",
            "project_id": project_id,
            "next_tool": "folovo_draft",
            "requires_user_confirmation": False,
            "message": "按目标平台生成 canonical 草稿和变体。",
            "next_command": f"folovo draft {project_id} --platform wechat,xiaohongshu",
        }

    review = read_json(project_id, "reviews/R1.json", {})
    if not review:
        return {
            "stage": "review",
            "project_id": project_id,
            "next_tool": "folovo_review",
            "requires_user_confirmation": False,
            "message": "跑质量门，展示引用/数字/来源/平台问题。",
            "next_command": f"folovo review {project_id} D1",
        }
    if review.get("content_sha256") != content_sha256(draft.get("markdown") or ""):
        return {
            "stage": "review",
            "project_id": project_id,
            "next_tool": "folovo_review",
            "requires_user_confirmation": False,
            "message": "草稿在审查后被修改（或审查记录来自旧版本），原质量门已失效；先重新 review。",
            "next_command": f"folovo review {project_id} D1",
        }
    if review.get("verdict") == "FAIL":
        failing = [
            result.get("platform")
            for result in (review.get("checks", {}).get("platforms") or [])
            if result.get("verdict") == "FAIL"
        ]
        target = failing[0] if failing else (load_project(project_id).get("primary_platform") or "wechat")
        return {
            "stage": "revise",
            "project_id": project_id,
            "next_tool": "folovo_draft",
            "requires_user_confirmation": False,
            "message": "质量门 FAIL；先修引用/来源/平台问题，再重新 review。",
            "issues": review.get("issues", []),
            "next_command": f"folovo draft {project_id} --platform {target}",
        }
    if draft.get("status") != "approved":
        return {
            "stage": "approve",
            "project_id": project_id,
            "next_tool": "folovo_approve",
            "requires_user_confirmation": True,
            "message": "质量门已过；让用户批准成稿，批准后才能导出。",
            "verdict": review.get("verdict"),
            "next_command": f"folovo approve {project_id} D1",
        }
    return {
        "stage": "export",
        "project_id": project_id,
        "next_tool": "folovo_export",
        "requires_user_confirmation": False,
        "message": "已批准；导出 Markdown 或 HTML。",
        "next_command": f"folovo export-draft {project_id} D1 --platform wechat --format both",
    }
