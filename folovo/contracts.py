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
    status: str = "completed",
    completed: Sequence[str] = (),
    observations: Sequence[str] = (),
    evidence_refs: Sequence[str] = (),
    goal_ref: str = "content-production",
    authorization_ref: str = "",
    business_owner_id: str = "owner-unassigned",
    workspace_id: str = "folovo-workspace",
) -> Dict[str, Dict[str, Any]]:
    """Build Folovo's four C-01 projections using shared ``ovo_acceptance.adapters``."""
    from ovo_acceptance import adapters

    task_result = {
        "schema": "ovo.task-result/1",
        "task_id": str(task_id or f"folovo:{project_id}"),
        "product": "folovo",
        "status": str(status or "completed"),
        "completed": list(completed) or [f"folovo project {project_id} processed"],
        "observations": list(observations) or ["content artifact prepared locally"],
        "evidence_refs": list(evidence_refs) or [f"projects/{project_id}"],
        "missing_conditions": [],
        "next_actions": [],
        "user_decision_required": False,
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
        state="delivered" if status == "completed" else "running",
    )
    result_receipt = adapters.receipt_from_task_result(
        task_result,
        origin_version=__version__,
        subject_id=project_id,
        source_ref=f"projects/{project_id}/task-result.json",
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
    actor: str,
    review_id: str,
    source_task_id: str = "",
    approved_at: str = "",
    format_ratio: str = "16:9",
    logline: str = "",
    duration_seconds: int = 45,
    out_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Produce a schema-validated ``ovo.storyboard-handoff/1`` for Vidovo consumption."""
    if not str(actor or "").strip() or not str(review_id or "").strip():
        raise ValueError("storyboard handoff requires explicit human approval (actor and review_id)")
    if not shots:
        raise ValueError("storyboard handoff requires at least one shot")
    content_hash = _sha256_text(draft_text)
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
            "review_id": str(review_id),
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
            "actor": str(actor),
            "approved_at": str(approved_at or now),
            "content_sha256": content_hash,
            "review_id": str(review_id),
        },
        "boundary": "分镜只承接已批准稿件的事实与媒体引用；拍摄、剪辑与 NLE 宿主验证仍是独立验收。",
    }
    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


__all__ = [
    "SEVEN_NODES",
    "export_c01_bundle",
    "export_proof_bundle",
    "export_storyboard_handoff",
    "import_askovo_reasoning",
]
