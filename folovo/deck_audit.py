"""Shared deck review and error-level discharge.

The rules are owned by ``ovo_content.deck``. This module runs the shared
predicate, adds the local collision fallback for older shared layers and keeps
every finding's stable id so a reflow is comparable across versions.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from . import knowledge
from .normalize import clean_text
from .slide_plan import REVIEW_SCHEMA

def _stable_finding_id(finding: Dict[str, Any], index: int = 0) -> str:
    """Give every finding a stable id even when an older shared layer omits it."""
    code = str(finding.get("code") or "finding")
    seed = "|".join(str(finding.get(key) or "") for key in
                    ("code", "page", "page_label", "detail", "claimed", "rendered"))
    return "%s@deck#%s" % (code, hashlib.sha1((seed + "|" + str(index)).encode("utf-8")).hexdigest()[:8])


def _stabilize_findings(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict):
            continue
        row = dict(finding)
        if not str(row.get("id") or "").strip():
            row["id"] = _stable_finding_id(row, index)
        rows.append(row)
    return rows


def _local_text_collisions(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A small collision fallback for shared layers that predate block review."""
    findings: List[Dict[str, Any]] = []
    for page in doc.get("pages") or []:
        if not isinstance(page, dict):
            continue
        blocks = [block for block in page.get("blocks") or []
                  if isinstance(block, dict) and isinstance(block.get("rect"), dict)
                  and str(block.get("role") or "text") != "decoration"]
        for left_index in range(len(blocks)):
            left = blocks[left_index]
            lr = left.get("rect") or {}
            for right_index in range(left_index + 1, len(blocks)):
                right = blocks[right_index]
                rr = right.get("rect") or {}
                try:
                    lx, ly = float(lr.get("x")), float(lr.get("y"))
                    lw, lh = float(lr.get("w")), float(lr.get("h"))
                    rx, ry = float(rr.get("x")), float(rr.get("y"))
                    rw, rh = float(rr.get("w")), float(rr.get("h"))
                except (TypeError, ValueError):
                    continue
                overlap_w = max(0.0, min(lx + lw, rx + rw) - max(lx, rx))
                overlap_h = max(0.0, min(ly + lh, ry + rh) - max(ly, ry))
                overlap = overlap_w * overlap_h
                smaller = min(lw * lh, rw * rh)
                if smaller <= 0 or overlap < smaller * 0.35:
                    continue
                findings.append({
                    "code": "text_collision",
                    "severity": "error",
                    "page": page.get("index"),
                    "page_label": page.get("label") or str(page.get("index") or ""),
                    "detail": "两块文字互相压住：%s / %s" % (
                        str(left.get("text") or "")[:24], str(right.get("text") or "")[:24]),
                })
    return findings


def _local_discharge(findings: List[Dict[str, Any]],
                     waivers: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fallback for older shared layers: match waivers by stable finding id."""
    errors = [row for row in findings if str(row.get("severity")) == "error"]
    waived: List[Dict[str, Any]] = []
    outstanding: List[Dict[str, Any]] = []
    for finding in errors:
        match = next((row for row in waivers
                      if str(row.get("id") or "") == str(finding.get("id") or "")
                      and str(row.get("reason") or "").strip()), None)
        if match:
            waived.append(dict(finding, reason=str(match.get("reason") or "")))
        else:
            outstanding.append(finding)
    return {
        "outstanding": outstanding,
        "waived": waived,
        "counts": {"error": len(errors), "waived": len(waived),
                   "outstanding": len(outstanding)},
    }


def run_deck_review(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Run the shared reviewer; when the shared layer is absent, say so plainly."""
    module = knowledge.shared_deck()
    if module is None:
        return {
            "schema": REVIEW_SCHEMA,
            "status": "unavailable",
            "ok": None,
            "verdict": "UNCHECKED",
            "reason": "ovo_content.deck 不可导入；只跑了本地密度与重复检查",
            "findings": [],
            "counts": {"error": 0, "warning": 0},
        }
    try:
        result = module.review(doc)
    except Exception as exc:  # noqa: BLE001 - 共享层异常不能变成「已通过」
        return {
            "schema": REVIEW_SCHEMA,
            "status": "error",
            "ok": None,
            "verdict": "INDETERMINATE",
            "reason": f"{type(exc).__name__}: {exc}",
            "findings": [],
            "counts": {"error": 0, "warning": 0},
        }
    result["status"] = "reviewed"
    findings = list(result.get("findings") or [])
    if not any(str(row.get("code")) == "text_collision" for row in findings
               if isinstance(row, dict)):
        findings.extend(_local_text_collisions(doc))
    result["findings"] = _stabilize_findings(findings)
    return result


def enforce_deck_review(review_doc: Dict[str, Any],
                        response: Dict[str, Any]) -> Dict[str, Any]:
    """Review a host submission and refuse mechanically provable defects.

    A host may still ship a deck with an acknowledged defect, but each error
    must be named: ``audit_waivers`` is a list of ``{id, reason}`` matching the
    finding ids in the review. A blanket ``audit_acknowledgement`` string is
    still accepted for compatibility and recorded as such, never as a pass.
    The shared layer being absent is not a defect — it returns UNCHECKED and
    does not block.
    """
    review = run_deck_review(review_doc)
    acknowledgement = clean_text(response.get("audit_acknowledgement") or "", 240)
    waivers = [row for row in response.get("audit_waivers") or []
               if isinstance(row, dict)]
    discharge = None
    if review.get("verdict") == "FAIL":
        shared = knowledge.shared_deck()
        if shared is not None and callable(getattr(shared, "discharge", None)):
            discharge = shared.discharge(review.get("findings") or [], waivers)
        else:
            discharge = _local_discharge(review.get("findings") or [], waivers)
        outstanding = (discharge or {}).get("outstanding") or []
        if outstanding and not acknowledgement:
            raise ValueError(
                "deck 未通过版式与对账检查：%s；修好后重提；确需放行时逐条在 "
                "response.audit_waivers 写 {id, reason}，或整体在 "
                "audit_acknowledgement 写明理由"
                % "；".join("p%s %s [%s]" % (item.get("page_label") or item.get("page") or "-",
                                              item.get("detail"), item.get("id"))
                           for item in outstanding[:4]))
        if acknowledgement:
            review["waiver_mode"] = "blanket"
        elif not outstanding:
            review["waiver_mode"] = "all_waived"
    review["acknowledgement"] = acknowledgement
    if discharge is not None:
        review["discharge"] = discharge
    return review
