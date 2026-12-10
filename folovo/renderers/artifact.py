"""Shared content-artifact projection for Growovo/Folovo handoff."""
from __future__ import annotations

from typing import Any, Dict

from .. import __version__, knowledge, platforms
from ..document_ir import CompiledDocument


def build_artifact(document: CompiledDocument, project: Dict[str, Any],
                   review_record: Dict[str, Any], language: str = "zh") -> Dict[str, Any]:
    shared = knowledge.shared_artifacts()
    if shared is None:
        raise ValueError("content artifact export requires ovo-lab")
    policy = platforms.load_profiles().get(document.platform)
    if not policy:
        raise ValueError("platform profile does not exist")
    content = document.markdown
    approval = document.approval
    return shared.require_artifact({
        "schema": shared.CONTENT_ARTIFACT_SCHEMA,
        "artifact_id": "folovo-" + shared.artifact_digest(
            {"project": document.project_id, "draft": document.draft_id,
             "review": document.review_id})[-32:],
        "artifact_type": {"x": "social_post", "email": "email"}.get(
            document.platform, "long_article"),
        "platform": document.platform, "language": language, "content": content,
        "provenance": {
            "content_engine_version": __version__,
            "platform_pack_digest": shared.artifact_digest(policy),
            "prompt_recipe_version": "",
            "source_digest": shared.artifact_digest({"content": content, "review": review_record}),
            "source_task_id": document.source_task_id,
        },
        "checks": [
            {"id": "draft_approval", "verdict": "PASS", "evidence_ref": document.review_id},
            {"id": "quality", "verdict": "PASS" if review_record.get("verdict") == "PASS"
             else "UNCHECKED", "evidence_ref": document.review_id,
             "notes": review_record.get("verdict")},
        ],
        "approval": {
            "actor": approval.get("actor", ""),
            "actor_role": approval.get("actor_role", ""),
            "approved_at": approval.get("approved_at", ""),
            "review_verdict": approval.get("review_verdict", ""),
            "content_sha256": approval.get("content_sha256", ""),
            "review_id": approval.get("review_id", ""),
            "channel": approval.get("channel", ""),
            **({"note": approval["note"]} if approval.get("note") else {}),
            **({"exception_reason": approval["exception_reason"]}
               if approval.get("exception_reason") else {}),
        },
        "status": "draft_ready", "delivery_state": "not_submitted",
    })
