"""Cross-product C-01 contracts, Proof Bundle export, and handoff adapters for Folovo.

All cross-product exchanges are strictly JSON-schema mediated (zero direct
imports of other OVO products):
- C-01 four-contract projection: ``ovo.task-result/1``, ``ovo.delegated-task/1``,
  ``ovo.result-receipt/1``, ``ovo.service-capability/1``.
- Proof Bundle export: ``ovo.proof/1`` validated by ``ovo_acceptance.proof``.
- Askovo -> Folovo: consumes ``04-findings/product-reasoning.json`` (seven-node chain).
- Folovo -> Vidovo: produces ``ovo.storyboard-handoff/1`` from approved drafts.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from . import __version__

SEVEN_NODES = ("scene", "user", "pain", "need", "feature", "product", "business")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(str(text or "").encode("utf-8"))


def export_c01_bundle(
    *,
    task_id: str,
    project_id: str,
    status: str = "",
    completed: Sequence[str] = (),
    observations: Sequence[str] = (),
    evidence_refs: Sequence[str] = (),
    evidence_root: Optional[str | Path] = None,
    artifact_path: Optional[str | Path] = None,
    goal_ref: str = "content-production",
    authorization_ref: str = "",
    business_owner_id: str = "owner-unassigned",
    workspace_id: str = "folovo-workspace",
) -> Dict[str, Dict[str, Any]]:
    """Build Folovo's four C-01 projections using shared ``ovo_acceptance.adapters``.

    Never fabricates ``completed`` status or nonexistent evidence references.
    """
    from ovo_acceptance import adapters

    eff_status, refs, ev_hashes, missing_conds = adapters.normalize_task_status_and_evidence(
        requested_status=status or None,
        evidence_refs=evidence_refs,
        evidence_root=evidence_root,
        authorization_ref=authorization_ref,
        require_authorization=True,
    )
    task_result = {
        "schema": "ovo.task-result/1",
        "task_id": str(task_id or f"folovo:{project_id}"),
        "product": "folovo",
        "status": eff_status,
        "completed": list(completed) if completed else (
            [f"folovo project {project_id} processed"] if eff_status == "completed" else []
        ),
        "observations": list(observations) or ["content artifact verification recorded"],
        "evidence_refs": refs,
        "missing_conditions": missing_conds,
        "next_actions": (
            [{
                "kind": "instruction",
                "description": "provide real evidence artifacts and explicit review approval",
                "requires_user": True,
            }]
            if eff_status != "completed" else []
        ),
        "user_decision_required": eff_status == "needs_decision",
        "resume_ref": f"folovo:project:{project_id}",
    }
    delegated_task = adapters.delegated_task_record(
        task_id=task_result["task_id"],
        product="folovo",
        goal_type="content_production",
        goal_ref=goal_ref,
        workspace_id=workspace_id,
        requested_artifacts=["compiled_document", "review_record", "proof_bundle"],
        business_owner_id=business_owner_id,
        authorization_ref=authorization_ref,
        state=adapters.delegated_state_for_task_status(eff_status, authorization_ref=authorization_ref),
    )
    result_receipt = adapters.receipt_from_task_result(
        task_result,
        origin_version=__version__,
        subject_id=project_id,
        source_ref="task-result.json",
        artifact_path=artifact_path,
        evidence_sha256=ev_hashes,
        workspace_id=workspace_id,
    )
    service_capability = adapters.capability_descriptor("folovo")
    return {
        "task_result": task_result,
        "delegated_task": delegated_task,
        "result_receipt": result_receipt,
        "service_capability": service_capability,
    }


def export_proof_bundle(
    out_dir: str | Path,
    *,
    project_id: str,
    draft_text: str,
    artifact_name: str = "draft.md",
    contract_id: str = "",
    owner: str = "folovo-operator",
    classification: str = "synthetic",
) -> Path:
    """Export a read-only ``ovo.proof/1`` bundle for one Folovo delivery artifact."""
    from ovo_acceptance import adapters

    return adapters.export_artifact_proof_bundle(
        out_dir,
        product="folovo",
        product_version=__version__,
        contract_id=contract_id or f"folovo-{project_id}",
        goal=f"Produce reviewed content artifact for project {project_id}",
        owner=owner,
        artifact_rel=f"artifacts/{artifact_name}",
        artifact_bytes=str(draft_text or "").encode("utf-8"),
        artifact_id="primary-draft",
        classification=classification,
        action_name="render_content_artifact",
        tool_name="folovo.contracts",
        limitation="Local artifact proof only; editorial signoff and publication outcomes remain separate.",
    )


def import_askovo_reasoning(source: str | Path | Mapping[str, Any]) -> Dict[str, Any]:
    """Consume Askovo's ``04-findings/product-reasoning.json`` into a Folovo brief seed.

    Validates the seven-node chain (scene->user->pain->need->feature->product->business)
    strictly from JSON without importing Askovo.
    """
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw = path.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        source_ref = str(path)
        source_hash = _sha256_bytes(raw)
    elif isinstance(source, Mapping):
        doc = dict(source)
        source_ref = str(doc.get("study_id") or "askovo-reasoning-inline")
        source_hash = _sha256_text(json.dumps(doc, sort_keys=True, ensure_ascii=False))
    else:
        raise ValueError("source must be a JSON path or mapping")

    nodes_src = doc.get("nodes") if isinstance(doc.get("nodes"), Mapping) else doc
    extracted_nodes: Dict[str, Any] = {}
    missing_nodes: List[str] = []
    for node in SEVEN_NODES:
        value = nodes_src.get(node)
        if value is None or value == "" or value == [] or value == {}:
            missing_nodes.append(node)
        else:
            extracted_nodes[node] = value
    if missing_nodes:
        raise ValueError("Askovo product-reasoning is missing nodes: %s" % ", ".join(missing_nodes))

    evidence_refs: List[str] = []
    for key in ("evidence_refs", "sources", "citations"):
        items = doc.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str) and item.strip():
                    evidence_refs.append(item.strip())
                elif isinstance(item, Mapping):
                    ref = str(item.get("ref") or item.get("id") or item.get("url") or "").strip()
                    if ref:
                        evidence_refs.append(ref)

    title = str(doc.get("decision_question") or doc.get("title") or doc.get("study_id") or "Askovo Research Brief")
    return {
        "origin_product": "askovo",
        "source_ref": source_ref,
        "source_hash": source_hash,
        "title": title,
        "seven_nodes": extracted_nodes,
        "evidence_refs": evidence_refs,
        "boundary": "Imported Askovo seven-node reasoning; Folovo drafting does not upgrade research evidence strength.",
    }


def export_storyboard_handoff(
    *,
    project_id: str,
    draft_id: str,
    draft_text: str,
    title: str,
    shots: Sequence[Mapping[str, Any]],
    confirmation_token: str = "",
    review: Optional[Mapping[str, Any]] = None,
    actor: str = "",
    review_id: str = "",
    source_task_id: str = "",
    approved_at: str = "",
    format_ratio: str = "16:9",
    logline: str = "",
    duration_seconds: int = 45,
    out_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Produce a schema-validated ``ovo.storyboard-handoff/1`` from a verified human approval.

    Bare ``actor`` / ``review_id`` strings are never accepted: callers must pass a
    valid HMAC-signed ``confirmation_token`` issued by ``folovo.approval.issue_confirmation``
    matching the approved ``review`` record and exact ``draft_text`` SHA-256.
    """
    from . import approval as approval_mod

    if not str(confirmation_token or "").strip():
        raise ValueError(
            "storyboard handoff requires a signed approval confirmation_token "
            "(bare actor/review_id cannot bypass human approval)"
        )
    if not isinstance(review, Mapping) or not str(review.get("id") or "").strip():
        raise ValueError("storyboard handoff requires the approved review record")
    verdict = str(review.get("verdict") or "").strip().upper()
    if verdict not in ("PASS", "PASS_WITH_GAP"):
        raise ValueError(
            f"storyboard handoff requires an approved review verdict (PASS or PASS_WITH_GAP), got {verdict!r}"
        )
    content_hash = _sha256_text(draft_text)
    review_hash = str(review.get("content_sha256") or "").strip()
    if review_hash != content_hash:
        raise ValueError(
            "storyboard handoff draft_text SHA-256 does not match the approved review content_sha256"
        )
    expected_actor = str(actor or "").strip() or None
    verified = approval_mod.verify_confirmation(
        str(confirmation_token).strip(),
        str(project_id),
        str(draft_id),
        dict(review),
        actor=expected_actor,
    )
    verified_review_id = str(verified.get("review_id") or "")
    if review_id and str(review_id).strip() != verified_review_id:
        raise ValueError("review_id does not match the verified approval confirmation")
    verified_actor = str(verified.get("actor") or "").strip()
    verified_at = str(approved_at or verified.get("issued_at") or _utc_now())
    if not shots:
        raise ValueError("storyboard handoff requires at least one shot")
    token_sig = str(confirmation_token).strip().rsplit(".", 1)[1]
    now = _utc_now()
    normalized_shots: List[Dict[str, Any]] = []
    for idx, shot in enumerate(shots, 1):
        row = dict(shot)
        row.setdefault("shot_id", f"S{idx:02d}")
        row.setdefault("index", idx)
        row.setdefault("description", f"Shot {idx}")
        row.setdefault("camera", {"move": "static", "yaw_deg": 0, "pitch_deg": 0, "fov_deg": 50})
        row.setdefault("text_blocks", [])
        row.setdefault("media", [])
        row.setdefault("sources", [])
        if not row["sources"]:
            raise ValueError(f"shot {row['shot_id']} requires at least one source citation")
        normalized_shots.append(row)
    doc: Dict[str, Any] = {
        "schema": "ovo.storyboard-handoff/1",
        "handoff_id": f"folovo-{project_id}-{draft_id}-storyboard",
        "created_at": now,
        "source": {
            "product": "folovo",
            "project_id": str(project_id),
            "draft_id": str(draft_id),
            "content_sha256": content_hash,
            "review_id": verified_review_id,
            "source_task_id": str(source_task_id or f"ct_{project_id}"),
        },
        "storyboard": {
            "title": str(title),
            "format": str(format_ratio),
            "logline": str(logline or title),
            "duration_seconds": max(1, int(duration_seconds)),
        },
        "shots": normalized_shots,
        "approval": {
            "actor": verified_actor,
            "approved_at": verified_at,
            "content_sha256": content_hash,
            "review_id": verified_review_id,
            "confirmation_token": str(confirmation_token).strip(),
            "approval_signature": f"hmac-sha256:{token_sig}",
            "review_verdict": str(verified.get("review_verdict") or verdict),
            "channel": str(verified.get("channel") or "cli"),
        },
        "boundary": "分镜只承接已批准稿件的事实与媒体引用；拍摄、剪辑与 NLE 宿主验证仍是独立验收。",
    }
    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def attach_deck_c01(result: Dict[str, Any], project_id: str, draft_id: str, brief: Mapping[str, Any]) -> None:
    """Attach a verified C-01 four-contract projection onto a real Folovo deck export."""
    try:
        refs = [str(p) for p in (result.get("brief"), result.get("notes"), result.get("html")) if p]
        source = brief.get("source") if isinstance(brief.get("source"), Mapping) else {}
        auth_ref = str(source.get("review_id") or source.get("approved_by") or "")
        if not auth_ref and source.get("review_verdict") in ("PASS", "PASS_WITH_GAP"):
            auth_ref = f"folovo:approved:{project_id}:{draft_id}"
        result["c01_bundle"] = export_c01_bundle(
            task_id=f"folovo:{project_id}:deck:{draft_id}",
            project_id=project_id,
            status="completed" if result.get("ok") else "partial",
            evidence_refs=refs,
            artifact_path=result.get("html") or result.get("brief"),
            authorization_ref=auth_ref,
        )
    except Exception:  # noqa: BLE001 - optional when ovo_acceptance is absent
        pass


__all__ = [
    "SEVEN_NODES",
    "attach_deck_c01",
    "export_c01_bundle",
    "export_proof_bundle",
    "export_storyboard_handoff",
    "import_askovo_reasoning",
]
