"""Risk-tiered low-friction content delivery for Folovo (FOL-01 / OVO-03 / OVO-04 / OVO-05)."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import approval, contracts, knowledge, projects, research, review as review_mod

SCHEMA = "folovo.risk-delivery/1"
RISK_TIERS: Tuple[str, ...] = ("low", "standard", "elevated", "high")
_TIER_ORDER: Dict[str, int] = {t: i for i, t in enumerate(RISK_TIERS)}
CONTENT_TASK_TIERS: Dict[str, str] = {
    "private_polish": "low", "internal_ppt": "low", "internal_deck": "low", "material_organize": "low",
    "personal_notes": "low", "personal_note": "low", "draft_outline": "low", "local_format": "low",
    "industry_analysis": "standard", "public_article": "standard", "product_spec": "standard",
    "external_deck": "standard", "research_brief": "standard", "content_draft": "standard",
    "brand_campaign": "elevated", "external_distribution": "elevated", "official_announcement": "elevated",
    "external_publish": "elevated", "external_marketing": "elevated", "outreach": "elevated",
    "payment": "high", "contract_signoff": "high", "irreversible_action": "high",
}
_SHARED_ALIAS = {
    "internal_ppt": "internal_deck", "personal_notes": "personal_note", "external_deck": "public_article",
    "brand_campaign": "external_publish", "external_distribution": "external_publish",
    "official_announcement": "external_publish",
}
_FALLBACK_POLICIES: Dict[str, Dict[str, Any]] = {
    "low": {"tier": "low", "auto_deliver": True, "require_topic_confirmation": False, "require_evidence_gate": False, "require_human_approval": False, "require_signed_authorization": False, "require_independent_verification": False, "require_external_receipt": False, "block_on_warnings": False, "allow_editable_delivery": True, "audit_log_always": True},
    "standard": {"tier": "standard", "auto_deliver": False, "require_topic_confirmation": True, "require_evidence_gate": True, "require_human_approval": False, "require_signed_authorization": False, "require_independent_verification": False, "require_external_receipt": False, "block_on_warnings": False, "allow_editable_delivery": True, "audit_log_always": True},
    "elevated": {"tier": "elevated", "auto_deliver": False, "require_topic_confirmation": True, "require_evidence_gate": True, "require_human_approval": True, "require_signed_authorization": True, "require_independent_verification": False, "require_external_receipt": True, "block_on_warnings": False, "allow_editable_delivery": True, "audit_log_always": True},
    "high": {"tier": "high", "auto_deliver": False, "require_topic_confirmation": True, "require_evidence_gate": True, "require_human_approval": True, "require_signed_authorization": True, "require_independent_verification": True, "require_external_receipt": True, "block_on_warnings": True, "allow_editable_delivery": False, "audit_log_always": True},
}
_ENGINE_TERMS = ("context_key", "needs-validation", "evidence.jsonl", "product-reasoning.json", "05-audit/")
_FILLER_TERMS = ("赋能", "助力", "打造", "闭环", "抓手", "全链路", "端到端", "护城河", "无缝", "一站式", "强大", "领先")
_HEDGING_TERMS = ("未验证", "不证明", "尚待核实", "假设")
_CITATION_RE = re.compile(r"\[E\d+\]|https?://")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|％|万|亿|美元|元|倍)\b")
_ACC_CACHE: Dict[str, Any] = {}
_ACC_MISSING: set = set()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _slug(title: str) -> str:
    return (re.sub(r"[^\w\u4e00-\u9fff-]+", "-", str(title or "draft").strip()).strip("-")[:48] or "draft").lower()


def _max_tier(a: str, b: str) -> str:
    return a if _TIER_ORDER[a] >= _TIER_ORDER[b] else b


def _load_ovo_acceptance(module_name: str):
    if module_name in _ACC_CACHE:
        return _ACC_CACHE[module_name]
    if module_name in _ACC_MISSING:
        return None
    full = "ovo_acceptance." + module_name
    try:
        _ACC_CACHE[module_name] = importlib.import_module(full)
        return _ACC_CACHE[module_name]
    except ImportError:
        pass
    roots = [Path(os.environ["OVO_LAB_HOME"]).expanduser()] if os.environ.get("OVO_LAB_HOME") else []
    roots.extend(p / "ovo-lab" for p in Path(__file__).resolve().parents if (p / "ovo-lab" / "ovo_acceptance" / f"{module_name}.py").is_file())
    for root in roots:
        text = str(root)
        added = text not in sys.path
        if added:
            sys.path.insert(0, text)
        try:
            _ACC_CACHE[module_name] = importlib.import_module(full)
            return _ACC_CACHE[module_name]
        except ImportError:
            if added and text in sys.path:
                sys.path.remove(text)
    _ACC_MISSING.add(module_name)
    return None


def classify_content_risk(
    task_kind: str, *, public_facing: bool = False, external_publish: bool = False, has_external_claims: bool = False,
) -> str:
    """Classify a Folovo content task into ``low`` / ``standard`` / ``elevated`` / ``high``."""
    key = str(task_kind or "").strip().lower().replace("-", "_").replace(" ", "_")
    tier = CONTENT_TASK_TIERS.get(key)
    rp = _load_ovo_acceptance("risk_policy")
    if rp is not None:
        shared = rp.classify_risk(_SHARED_ALIAS.get(key, key), external_write=bool(external_publish),
                                  public_facing=bool(public_facing or has_external_claims))
        tier = _max_tier(tier, shared) if tier else shared
    else:
        tier = tier or "standard"
    if public_facing or has_external_claims:
        tier = _max_tier(tier, "standard")
    if external_publish:
        tier = _max_tier(tier, "elevated")
    return tier


def _resolve_draft_input(draft_text_or_path: Any) -> Tuple[str, str]:
    if isinstance(draft_text_or_path, Path):
        p = draft_text_or_path.expanduser().resolve()
        return p.read_text(encoding="utf-8"), str(p)
    raw = str(draft_text_or_path or "")
    if raw and "\n" not in raw and len(raw) < 4096:
        cand = Path(raw).expanduser()
        if cand.is_file():
            return cand.read_text(encoding="utf-8"), str(cand.resolve())
    return raw, ""


def _chk(check_id: str, verdict: str, severity: str, detail: str, blocking: bool = False) -> Dict[str, Any]:
    return {"check_id": check_id, "verdict": verdict, "severity": severity, "detail": detail, "blocking": blocking}


def _lint_content(text: str, *, tier: str, has_external_claims: bool = False) -> List[Dict[str, Any]]:
    stripped = text.strip()
    if not stripped:
        return [_chk("non_empty_content", "FAIL", "error", "Draft content is empty.", True)]
    checks = [_chk("non_empty_content", "PASS", "info", f"{len(stripped)} chars present")]
    engine_hits = [t for t in _ENGINE_TERMS if t in stripped]
    filler_hits = [t for t in _FILLER_TERMS if t in stripped]
    lang_mod = knowledge.shared_language()
    if lang_mod is not None and hasattr(lang_mod, "check_text"):
        try:
            for f in (lang_mod.check_text(stripped).get("findings") or []):
                code, match = str(f.get("code") or ""), str(f.get("match") or f.get("code") or "")
                if "engine" in code and match not in engine_hits:
                    engine_hits.append(match)
                elif f.get("severity") == "warning" and match and match not in filler_hits and len(filler_hits) < 6:
                    filler_hits.append(match)
        except Exception:
            pass
    if engine_hits:
        hard = tier != "low"
        checks.append(_chk("language_engine_terms", "FAIL" if hard else "PASS_WITH_GAP", "error" if hard else "warning",
                           "Internal engine terms in draft: " + ", ".join(engine_hits[:5]), hard))
    elif filler_hits:
        checks.append(_chk("language_filler", "PASS_WITH_GAP", "warning", "AI filler detected: " + ", ".join(filler_hits[:6])))
    else:
        checks.append(_chk("language_hygiene", "PASS", "info", "No engine jargon or banned filler detected"))

    numbers, has_cite = _NUMBER_RE.findall(stripped), bool(_CITATION_RE.search(stripped))
    risk_hits = [w for w in review_mod.RISK_WORDS if w in stripped]
    if risk_hits:
        checks.append(_chk("fact_risk_words", "PASS_WITH_GAP", "warning", "Unverified risk phrasing: " + ", ".join(risk_hits[:4])))
    if (numbers or has_external_claims) and not has_cite:
        checks.append(_chk("fact_citations", "PASS_WITH_GAP", "warning", f"Found {len(numbers)} numeric claim(s) without citation."))
    else:
        checks.append(_chk("fact_citations", "PASS", "info", "Citation hygiene checked"))
    paras = [p for p in re.split(r"\n\s*\n", stripped) if p.strip()]
    hedged = sum(1 for p in paras[:-1] if any(h in p for h in _HEDGING_TERMS))
    if len(paras) >= 3 and hedged >= 2:
        checks.append(_chk("boundary_scattered", "PASS_WITH_GAP", "warning", f"Boundary caveats scattered across {hedged} paragraphs."))
    else:
        checks.append(_chk("boundary_hygiene", "PASS", "info", "Boundary structure acceptable"))
    return checks


def _check_elevated_gates(
    text: str, *, tier: str, project_id: str, draft_id: str, confirmation_token: str,
    review_record: Optional[Mapping[str, Any]], actor: str, evidence_items: Optional[Sequence[Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    extra: List[Dict[str, Any]] = []
    meta = {"has_confirmation": False, "has_signed_authorization": False, "approved_actor": ""}
    if project_id:
        try:
            gate = research.gate(project_id)
            ev_ok = not bool(gate.get("blocked"))
            ev_detail = "project evidence gate passed" if ev_ok else "；".join(gate.get("blockers") or ["evidence insufficient"])
        except Exception as exc:
            ev_ok, ev_detail = False, f"project evidence lookup failed: {exc}"
    else:
        ev_count = len(list(evidence_items or ()))
        ev_ok, ev_detail = ev_count >= 4, f"{ev_count} evidence items provided (minimum 4 required)"
    extra.append(_chk("evidence_gate", "PASS" if ev_ok else "FAIL", "info" if ev_ok else "error", ev_detail, not ev_ok))

    rec = dict(review_record) if isinstance(review_record, Mapping) else {}
    if not rec and project_id:
        loaded = projects.read_json(project_id, "reviews/R1.json", {})
        rec = loaded if isinstance(loaded, dict) else {}
    verdict = str(rec.get("verdict") or "").upper()
    review_ok = (bool(rec.get("id")) and (verdict == "PASS" or (verdict == "PASS_WITH_GAP" and tier != "high"))
                 and rec.get("content_sha256") == review_mod.content_sha256(text))
    extra.append(_chk("review_binding", "PASS" if review_ok else "FAIL", "info" if review_ok else "error",
                      f"review {rec.get('id')} ({verdict}) bound to content SHA-256" if review_ok
                      else "Valid review record matching current draft content_sha256 is required.", not review_ok))

    token = str(confirmation_token or "").strip()
    if token and review_ok:
        try:
            verified = approval.verify_confirmation(token, project_id or "direct", draft_id, rec, actor=str(actor or "").strip() or None)
            meta["has_confirmation"] = meta["has_signed_authorization"] = True
            meta["approved_actor"] = str(verified.get("actor") or "")
            extra.append(_chk("hmac_human_approval", "PASS", "info", f"HMAC approval verified for {meta['approved_actor']}"))
        except ValueError as exc:
            extra.append(_chk("hmac_human_approval", "FAIL", "error", f"HMAC approval failed: {exc}", True))
    else:
        extra.append(_chk("hmac_human_approval", "FAIL", "error", "Signed HMAC confirmation_token required for elevated/high risk.", True))
    return extra, meta


def _evaluate_gate(
    tier: str,
    checks: List[Dict[str, Any]],
    *,
    has_confirmation: bool,
    has_signed_auth: bool,
    has_independent_review: bool = False,
    has_external_receipt: bool = False,
    delivery_mode: str = "draft",
) -> Dict[str, Any]:
    """Evaluate risk gate keeping authorization, independent review, and external receipt strictly separate."""
    mode = str(delivery_mode or "draft").strip().lower()
    rp = _load_ovo_acceptance("risk_policy")
    if rp is not None:
        kwargs: Dict[str, Any] = {
            "has_confirmation": bool(has_confirmation),
            "has_signed_authorization": bool(has_signed_auth),
            "has_independent_review": bool(has_independent_review),
            "has_external_receipt": bool(has_external_receipt),
        }
        try:
            return rp.evaluate_risk_gate(tier, checks, delivery_mode=mode, **kwargs)
        except TypeError:
            # Older ovo_acceptance.risk_policy without delivery_mode parameter:
            # enforce strict local fallback when mode == "draft" so we never fake has_external_receipt.
            if mode != "draft":
                return rp.evaluate_risk_gate(tier, checks, **kwargs)
    policy = dict(_FALLBACK_POLICIES[tier])
    warns = [c for c in checks if c["verdict"] == "PASS_WITH_GAP"]
    blockers = [{"code": "check_failed", "source": c["check_id"], "detail": c["detail"]}
                for c in checks if c["verdict"] == "FAIL" and (policy["require_evidence_gate"] or c.get("blocking"))]
    if policy["require_topic_confirmation"] and not has_confirmation:
        blockers.append({"code": "missing_topic_confirmation", "source": "gate:topic_confirmation",
                         "detail": "Topic or scope confirmation is required before delivery."})
    if policy["require_signed_authorization"] and not has_signed_auth:
        blockers.append({"code": "missing_signed_authorization", "source": "gate:signed_authorization",
                         "detail": "Signed authorization required."})
    if policy["require_independent_verification"] and not has_independent_review:
        blockers.append({"code": "missing_independent_verification", "source": "gate:independent_verification",
                         "detail": "Independent review by a separate reviewer is required for high-risk tasks."})
    if policy["require_external_receipt"] and mode != "draft" and not has_external_receipt:
        blockers.append({"code": "missing_external_receipt", "source": "gate:external_receipt",
                         "detail": "External execution receipt from Growovo Action Gateway is required for external publish."})
    if policy["block_on_warnings"] and warns:
        blockers.append({"code": "warning_blocked_by_policy", "source": warns[0]["check_id"], "detail": warns[0]["detail"]})
    return {
        "schema": "ovo.risk-policy/1",
        "tier": tier,
        "delivery_mode": mode,
        "policy": policy,
        "verdict": "FAIL" if blockers else ("PASS_WITH_GAP" if warns else "PASS"),
        "allowed": not blockers,
        "can_auto_deliver": (not blockers) and policy["auto_deliver"],
        "evidence_separation": {
            "topic_confirmation": bool(has_confirmation),
            "signed_authorization": bool(has_signed_auth),
            "independent_review": bool(has_independent_review),
            "external_receipt": bool(has_external_receipt),
        },
        "logging_items": list(checks),
        "display_warnings": [{"code": "check_warning", "source": w["check_id"], "detail": w["detail"]} for w in warns],
        "blocking_reasons": blockers,
    }


def _verify_independent_review(
    independent_review_record: Optional[Mapping[str, Any]],
    text: str,
    *,
    approved_actor: str,
) -> Tuple[bool, str]:
    """Verify an independent review record produced by a distinct reviewer."""
    if not isinstance(independent_review_record, Mapping) or not independent_review_record:
        return False, "No independent review record supplied."
    reviewer = str(
        independent_review_record.get("reviewer")
        or independent_review_record.get("checked_by")
        or independent_review_record.get("actor")
        or ""
    ).strip()
    if not reviewer:
        return False, "Independent review record missing reviewer identity."
    if approved_actor and reviewer.lower() == approved_actor.strip().lower():
        return False, f"Independent reviewer {reviewer!r} must be distinct from authorizing actor {approved_actor!r}."
    verdict = str(independent_review_record.get("verdict") or "").strip().upper()
    if verdict != "PASS":
        return False, f"Independent review verdict must be PASS (got {verdict or 'empty'})."
    expected_sha = review_mod.content_sha256(text)
    if independent_review_record.get("content_sha256") != expected_sha:
        return False, "Independent review content_sha256 does not match current draft."
    return True, f"Independent review verified by {reviewer}."


def _verify_external_receipt(external_receipt: Optional[Mapping[str, Any]]) -> Tuple[bool, str]:
    """Verify an external publication receipt emitted by an execution gateway."""
    if not isinstance(external_receipt, Mapping) or not external_receipt:
        return False, "No external execution receipt supplied; external publish must route through Growovo Action Gateway."
    receipt_id = str(external_receipt.get("receipt_id") or external_receipt.get("id") or "").strip()
    gateway = str(external_receipt.get("gateway") or external_receipt.get("source") or "").strip().lower()
    external_ref = str(
        external_receipt.get("external_url")
        or external_receipt.get("platform_post_id")
        or external_receipt.get("external_ref")
        or ""
    ).strip()
    status = str(external_receipt.get("status") or external_receipt.get("verification_state") or "").strip().lower()
    if not receipt_id or not external_ref:
        return False, "External receipt requires non-empty receipt_id and external_url/platform_post_id."
    if status and status not in ("confirmed", "published", "observed", "succeeded", "delivered"):
        return False, f"External receipt status is not confirmed ({status})."
    return True, f"External receipt {receipt_id} verified via {gateway or 'external_gateway'} ({external_ref})."


def _enforce_no_downgrade(requested_tier: Optional[str], baseline_tier: str) -> str:
    """Allow callers to escalate risk tier, NEVER downgrade below classified baseline."""
    if requested_tier is None or not str(requested_tier).strip():
        return baseline_tier
    req = str(requested_tier).strip().lower()
    if req not in RISK_TIERS:
        raise ValueError(f"unknown risk_tier: {req!r} (expected {', '.join(RISK_TIERS)})")
    rp = _load_ovo_acceptance("risk_policy")
    if rp is not None and hasattr(rp, "enforce_min_tier"):
        return rp.enforce_min_tier(req, baseline_tier, allow_downgrade=False)
    if _TIER_ORDER[req] < _TIER_ORDER[baseline_tier]:
        raise ValueError(
            f"risk_tier downgrade prohibited: baseline={baseline_tier!r} cannot be lowered to requested={req!r}"
        )
    return _max_tier(baseline_tier, req)


def _project_business_view(task_payload: Mapping[str, Any], tier: str) -> Dict[str, Any]:
    bv = _load_ovo_acceptance("business_view")
    if bv is not None:
        return bv.project_business_view(task_payload, product="folovo", risk_tier=tier)
    return {
        "schema": "ovo.business-view/1", "product": "folovo", "status": str(task_payload.get("status") or "completed"),
        "risk_tier": tier, "outcome_summary": str(task_payload.get("summary") or "Folovo 内容交付已处理。"),
        "deliverables": list(task_payload.get("deliverables") or []), "blockers": list(task_payload.get("blockers") or []),
        "decisions_needed": list(task_payload.get("decisions_needed") or []),
        "next_step": str(task_payload.get("next_step") or "核对交付物并按需编辑。"),
        "human_effort_minutes": {"supervision": 0.0, "confirmation": 0.0, "rework": 0.0, "acceptance": 0.0, "total": 0.0},
        "technical_details_ref": f"task:folovo:{task_payload.get('task_id') or 'direct'}",
    }


def direct_deliver(
    draft_text_or_path: Any, *, task_kind: str = "private_polish", output_dir: Optional[str | Path] = None,
    risk_tier: Optional[str] = None, title: str = "Draft", public_facing: bool = False,
    external_publish: bool = False, has_external_claims: bool = False, project_id: str = "",
    draft_id: str = "D1", confirmation_token: str = "", review_record: Optional[Mapping[str, Any]] = None,
    independent_review_record: Optional[Mapping[str, Any]] = None,
    external_receipt: Optional[Mapping[str, Any]] = None,
    actor: str = "", evidence_items: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    """Deliver content with monotonic risk-proportional friction and strictly separated evidence."""
    text, source_path = _resolve_draft_input(draft_text_or_path)
    baseline_tier = classify_content_risk(
        task_kind,
        public_facing=public_facing,
        external_publish=external_publish,
        has_external_claims=has_external_claims,
    )
    # FIX-03: Callers may escalate risk_tier, NEVER downgrade below classified baseline.
    tier = _enforce_no_downgrade(risk_tier, baseline_tier)
    delivery_mode = "external_publish" if external_publish else "draft"

    checks = _lint_content(text, tier=tier, has_external_claims=has_external_claims)
    skipped_gates: List[str] = []
    meta = {
        "has_confirmation": True,
        "has_signed_authorization": False,
        "has_independent_review": False,
        "has_external_receipt": False,
        "approved_actor": "",
    }
    if tier == "low":
        skipped_gates = ["topic_confirmation", "outline_confirmation", "evidence_gate_4_items", "hmac_human_approval"]
        gate_eval = _evaluate_gate(
            "low", checks,
            has_confirmation=False, has_signed_auth=False,
            has_independent_review=False, has_external_receipt=False,
            delivery_mode=delivery_mode,
        )
    elif tier == "standard":
        skipped_gates = ["hmac_human_approval"]
        gate_eval = _evaluate_gate(
            "standard", checks,
            has_confirmation=True, has_signed_auth=False,
            has_independent_review=False, has_external_receipt=False,
            delivery_mode=delivery_mode,
        )
    else:
        extra, elev_meta = _check_elevated_gates(
            text, tier=tier, project_id=project_id, draft_id=draft_id, confirmation_token=confirmation_token,
            review_record=review_record, actor=actor, evidence_items=evidence_items)
        meta.update(elev_meta)
        checks.extend(extra)

        # FIX-04: Independent review & external receipt verified independently (never from signed auth!)
        indep_ok, indep_detail = _verify_independent_review(
            independent_review_record, text, approved_actor=meta.get("approved_actor") or str(actor or "")
        )
        meta["has_independent_review"] = indep_ok
        if tier == "high" or independent_review_record is not None:
            checks.append(_chk(
                "independent_review",
                "PASS" if indep_ok else "FAIL",
                "info" if indep_ok else "error",
                indep_detail,
                blocking=(tier == "high" and not indep_ok),
            ))

        ext_ok, ext_detail = _verify_external_receipt(external_receipt)
        meta["has_external_receipt"] = ext_ok
        if external_publish or external_receipt is not None:
            checks.append(_chk(
                "external_receipt",
                "PASS" if ext_ok else "FAIL",
                "info" if ext_ok else "error",
                ext_detail,
                blocking=(external_publish and not ext_ok),
            ))

        gate_eval = _evaluate_gate(
            tier, checks,
            has_confirmation=meta["has_confirmation"],
            has_signed_auth=meta["has_signed_authorization"],
            has_independent_review=meta["has_independent_review"],
            has_external_receipt=meta["has_external_receipt"],
            delivery_mode=delivery_mode,
        )

    blocked, content_sha = not bool(gate_eval.get("allowed", False)), _sha256_text(text)
    delivered, deliverable_path = not blocked, ""
    if external_publish:
        delivery_state = "external_published" if (delivered and meta["has_external_receipt"]) else "blocked_pending_gateway"
    else:
        delivery_state = "draft_delivered" if delivered else "blocked"

    if delivered and output_dir is not None and str(output_dir).strip():
        out_root = Path(output_dir).expanduser().resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        target = out_root / f"{_slug(title)}.md"
        target.write_text(text, encoding="utf-8")
        deliverable_path = str(target)

    blockers = [b["detail"] for b in (gate_eval.get("blocking_reasons") or [])]
    decisions: List[str] = []
    if blocked and tier in ("elevated", "high"):
        if not meta["has_signed_authorization"]:
            decisions.append(f"请在终端运行 `folovo approve {project_id or '<project>'} {draft_id} --actor <name>` 完成具名签核")
        if tier == "high" and not meta["has_independent_review"]:
            decisions.append("请由另一位独立复核人提供绑定当前内容哈希的独立复核记录")
        if external_publish and not meta["has_external_receipt"]:
            decisions.append("外部发布必须经由 Growovo Action Gateway 执行并回传外部执行回执，不可由 Folovo 直接绕过发布")

    business_view = _project_business_view({
        "task_id": project_id or f"direct-{content_sha[7:15]}", "product": "folovo",
        "status": "completed" if delivered else ("needs_decision" if decisions else "unable_to_complete"),
        "summary": (
            f"已完成「{title}」{'外部发布核验' if external_publish else '草稿交付'}（{tier} 风险）。" if delivered
            else f"「{title}」在 {tier} 风险门禁被拦截，需先补齐证据、人工签核、独立复核或外部回执。"
        ),
        "deliverables": [deliverable_path or f"{title}（可编辑文本）"] if delivered else [],
        "blockers": blockers, "decisions_needed": decisions,
        "next_step": "直接使用或继续编辑交付稿。" if delivered else (decisions[0] if decisions else blockers[0]),
    }, tier)

    result: Dict[str, Any] = {
        "schema": SCHEMA, "ok": delivered, "delivered": delivered, "blocked": blocked,
        "editable": bool(gate_eval.get("policy", {}).get("allow_editable_delivery", True)),
        "title": title, "task_kind": task_kind,
        "baseline_risk_tier": baseline_tier,
        "risk_tier": tier,
        "delivery_mode": delivery_mode,
        "delivery_state": delivery_state,
        "gateway_required": "growovo.action_gateway" if external_publish else None,
        "evidence_separation": {
            "signed_authorization": bool(meta["has_signed_authorization"]),
            "independent_review": bool(meta["has_independent_review"]),
            "external_receipt": bool(meta["has_external_receipt"]),
        },
        "verdict": gate_eval.get("verdict"),
        "content": text if delivered else "", "content_sha256": content_sha, "deliverable_path": deliverable_path,
        "skipped_gates": skipped_gates, "display_warnings": gate_eval.get("display_warnings") or [],
        "blocking_reasons": gate_eval.get("blocking_reasons") or [], "approved_actor": meta.get("approved_actor") or "",
        "audit_log": {
            "recorded_at": _utc_now(), "task_kind": task_kind,
            "baseline_risk_tier": baseline_tier, "risk_tier": tier,
            "delivery_mode": delivery_mode, "delivery_state": delivery_state,
            "content_sha256": content_sha, "source_path": source_path,
            "skipped_gates": skipped_gates,
            "evidence_separation": {
                "signed_authorization": bool(meta["has_signed_authorization"]),
                "independent_review": bool(meta["has_independent_review"]),
                "external_receipt": bool(meta["has_external_receipt"]),
            },
            "checks": gate_eval.get("logging_items") or checks, "verdict": gate_eval.get("verdict"),
        },
        "business_view": business_view,
    }
    if output_dir is not None and str(output_dir).strip():
        out_root = Path(output_dir).expanduser().resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        audit_file = out_root / f"{_slug(title)}.delivery-audit.json"
        audit_file.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["audit_path"] = str(audit_file)
    return result


def handle_mcp_export(fmt: str, arguments: Mapping[str, Any]) -> Dict[str, Any]:
    if fmt == "direct_deliver":
        return direct_deliver(
            arguments.get("draft") or arguments.get("content") or arguments.get("file") or "",
            task_kind=str(arguments.get("task_kind") or "private_polish"), output_dir=arguments.get("out") or None,
            risk_tier=arguments.get("risk_tier") or None, title=str(arguments.get("title") or "Draft"),
            public_facing=bool(arguments.get("public_facing", False)), external_publish=bool(arguments.get("external_publish", False)),
            has_external_claims=bool(arguments.get("has_external_claims", False)), project_id=str(arguments.get("project") or ""),
            draft_id=str(arguments.get("draft_id") or "D1"), confirmation_token=str(arguments.get("confirmation_token") or ""),
            review_record=arguments.get("review") or arguments.get("review_record"),
            actor=str(arguments.get("actor") or ""), evidence_items=arguments.get("evidence_items"))
    if fmt == "storyboard_handoff":
        doc = contracts.export_storyboard_handoff(
            project_id=str(arguments.get("project") or ""), draft_id=str(arguments.get("draft_id") or "D1"),
            draft_text=str(arguments.get("draft_text") or arguments.get("content") or ""),
            title=str(arguments.get("title") or "Storyboard"), shots=arguments.get("shots") or (),
            confirmation_token=str(arguments.get("confirmation_token") or ""),
            review=arguments.get("review") or arguments.get("review_record"), actor=str(arguments.get("actor") or ""),
            review_id=str(arguments.get("review_id") or ""), format_ratio=str(arguments.get("format_ratio") or "16:9"),
            logline=str(arguments.get("logline") or ""), duration_seconds=int(arguments.get("duration_seconds") or 45),
            out_path=arguments.get("out") or None)
        hp = _load_ovo_acceptance("handoff_pipeline")
        return dict(doc, handoff_receipt=hp.folovo_to_vidovo(doc)) if hp is not None else doc
    raise ValueError(f"unsupported risk_delivery export format: {fmt}")


def handle_mcp_context(arguments: Mapping[str, Any]) -> Dict[str, Any]:
    source = arguments.get("askovo_reasoning") or arguments.get("source") or arguments.get("file")
    if source is None:
        raise ValueError("import_askovo_reasoning requires askovo_reasoning or file")
    imported = contracts.import_askovo_reasoning(source)
    hp = _load_ovo_acceptance("handoff_pipeline")
    if hp is not None:
        raw_doc = json.loads(Path(source).read_text(encoding="utf-8")) if isinstance(source, (str, Path)) else dict(source)
        try:
            imported["handoff_receipt"] = hp.askovo_to_folovo(raw_doc)
        except Exception:
            pass
    return imported


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m folovo.risk_delivery")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_cls = sub.add_parser("classify")
    p_cls.add_argument("task_kind")
    p_cls.add_argument("--public", action="store_true")
    p_cls.add_argument("--external-publish", action="store_true")
    p_cls.add_argument("--external-claims", action="store_true")
    p_del = sub.add_parser("deliver")
    p_del.add_argument("source")
    p_del.add_argument("--task-kind", default="private_polish")
    p_del.add_argument("--risk-tier", default="")
    p_del.add_argument("--title", default="Draft")
    p_del.add_argument("--out", default="")
    args = parser.parse_args(argv)
    if args.cmd == "classify":
        tier = classify_content_risk(args.task_kind, public_facing=args.public,
                                     external_publish=args.external_publish, has_external_claims=args.external_claims)
        print(json.dumps({"task_kind": args.task_kind, "risk_tier": tier}, ensure_ascii=False))
        return 0
    res = direct_deliver(args.source, task_kind=args.task_kind, output_dir=args.out or None,
                         risk_tier=args.risk_tier or None, title=args.title)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
