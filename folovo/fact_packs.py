"""Scientific fact pack consumer for Folovo (CORE-174 / F-AUTH-01).

Consumers read JSON only and verify embedded evidence, link and receipt digests
themselves. Three outcomes stay separate:
- invalid pack or tampered proof: ValueError, zero writes to active items/history;
- candidate-only fact (legacy /1 or non-established status): candidate ledger only;
- formal /2 supported/verified fact or authorized withdrawal: active pool update,
  history append, and affected-draft flagging without rewriting past drafts.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from . import projects
from .normalize import clean_text, iso, now_utc
from .projects import load_project, read_jsonl, write_json, write_jsonl

FACT_PACK_SCHEMA_V1 = "resovo.scientific-fact-pack/1"
FACT_PACK_SCHEMA_V2 = "resovo.scientific-fact-pack/2"
FACT_PACK_ACCEPTED_STATUSES = ("supported", "verified")
PLACEHOLDER_TOKENS = {
    "", "unspecified", "unspecified_scope", "unspecified scope",
    "placeholder", "todo", "tbd", "n/a", "na", "none", "-",
}
REQUIRED_FACT_FIELDS = (
    "scope", "conditions", "evidence_classes", "limitations",
    "claim_id", "claim", "status",
)


def _canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _verify_record_digest(record: Mapping[str, Any]) -> bool:
    expected = record.get("record_sha256")
    if not isinstance(expected, str) or not expected:
        return False
    return expected == _canonical_sha256({k: v for k, v in record.items() if k != "record_sha256"})


def _statement_digest(statement: Any, scope: Any, conditions: Any, limitations: Any) -> str:
    return _canonical_sha256({
        "statement": str(statement or "").strip(),
        "scope": str(scope or "").strip(),
        "conditions": [str(c) for c in (conditions or [])],
        "limitations": [str(x) for x in (limitations or [])],
    })


def _is_placeholder(value: Any) -> bool:
    return value is None or str(value).strip().lower() in PLACEHOLDER_TOKENS


def _is_approved_judgment(jdg: Mapping[str, Any], claim_id: str, claim_version: Optional[int] = None) -> bool:
    if jdg.get("actor_type") not in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED"):
        return False
    if jdg.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
        return False
    if jdg.get("confirmation_channel") == "mcp_agent":
        return False
    if not str(jdg.get("approval_receipt_sha256") or "").strip():
        return False
    if claim_id not in (jdg.get("target_ids") or []):
        return False
    versions = jdg.get("target_versions") or {}
    if claim_version is not None and claim_id in versions:
        try:
            if int(versions[claim_id]) not in {int(claim_version), max(1, int(claim_version) - 1)}:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _is_grounded_runner_receipt(ev: Mapping[str, Any]) -> bool:
    if not (
        ev.get("evidence_class") == "run_receipt"
        and ev.get("verification_method") == "resovo_receipt_runner"
        and ev.get("verification_status") == "PASS"
    ):
        return False
    meta = ev.get("metadata") or {}
    if meta.get("exit_code") != 0 or meta.get("timed_out"):
        return False
    if meta.get("missing_inputs") or meta.get("missing_outputs") or meta.get("stale_outputs"):
        return False
    return bool(meta.get("input_digests"))


def _validate_v2_fact(source_project: str, fact: Mapping[str, Any], index: int) -> None:
    for field in REQUIRED_FACT_FIELDS + ("claim_version", "statement_digest", "evidence_records", "support_links"):
        if field not in fact:
            raise ValueError("facts[%d] 缺少必填字段 %s；事实包必须携带证据边界与来源回执" % (index, field))
    if _is_placeholder(fact.get("scope")):
        raise ValueError("facts[%d] scope 为空或占位范围，拒绝作为正式证据" % index)
    claim_id = str(fact.get("claim_id") or "")
    if _is_placeholder(claim_id) or not str(fact.get("claim") or "").strip():
        raise ValueError("facts[%d] claim_id 或 claim 为空" % index)
    computed_stmt = _statement_digest(fact.get("claim"), fact.get("scope"), fact.get("conditions"), fact.get("limitations"))
    if fact.get("statement_digest") != computed_stmt:
        raise ValueError("facts[%d] statement_digest 校验失败：主张或边界被篡改" % index)

    evidence_records = fact.get("evidence_records")
    support_links = fact.get("support_links")
    if not isinstance(evidence_records, list) or not isinstance(support_links, list):
        raise ValueError("facts[%d] evidence_records/support_links 必须为数组" % index)
    if not evidence_records:
        raise ValueError("facts[%d] 证据清单为空，不能进入正式证据" % index)

    ev_map: Dict[str, Dict[str, Any]] = {}
    for ev in evidence_records:
        if not isinstance(ev, dict) or not _verify_record_digest(ev):
            raise ValueError("facts[%d] 存在哈希校验失败的 evidence 记录" % index)
        if ev.get("project_id") != source_project:
            raise ValueError("facts[%d] evidence %s 跨项目引用，拒绝" % (index, ev.get("id")))
        if ev.get("lifecycle_scope", "active") != "active" or ev.get("verification_status") != "PASS":
            raise ValueError("facts[%d] evidence %s 非有效 PASS 证据" % (index, ev.get("id")))
        if _is_placeholder(ev.get("summary")) or str(ev.get("verification_authority") or "") == "PROPOSED":
            raise ValueError("facts[%d] evidence %s 缺少有效验证来源" % (index, ev.get("id")))
        ev_map[str(ev["id"])] = ev

    linked_ev_ids: set[str] = set()
    verified_against_links = set()
    for lk in support_links:
        if not isinstance(lk, dict) or not _verify_record_digest(lk):
            raise ValueError("facts[%d] 存在哈希校验失败的 link 记录" % index)
        if lk.get("source_id") != claim_id or lk.get("target_id") not in ev_map:
            raise ValueError("facts[%d] link 未指向本条目的有效证据" % index)
        if lk.get("relation") not in ("supported_by", "verified_against"):
            raise ValueError("facts[%d] link 关系 %s 不支持结论" % (index, lk.get("relation")))
        if lk.get("confidence", "registered_deterministic") != "registered_deterministic":
            raise ValueError("facts[%d] link 置信类型非确定性关系" % index)
        if lk.get("claim_digest") != computed_stmt:
            raise ValueError("facts[%d] link 绑定的主张摘要与当前主张版本不一致" % index)
        linked_ev_ids.add(str(lk["target_id"]))
        if lk.get("relation") == "verified_against":
            verified_against_links.add(str(lk["target_id"]))

    ev_ids = [str(e) for e in fact.get("evidence_ids") or []]
    if not ev_ids or not set(ev_ids).issubset(ev_map.keys()) or not linked_ev_ids:
        raise ValueError("facts[%d] evidence_ids 为空或未与链接证据对应" % index)
    if not (linked_ev_ids & set(ev_ids)):
        raise ValueError("facts[%d] support_links 与 evidence_ids 无交集" % index)

    status = str(fact.get("status") or "").lower()
    if status == "verified":
        receipts = fact.get("verification_receipts") or []
        ok_receipt = False
        for r in receipts:
            if not isinstance(r, dict) or not _verify_record_digest(r):
                raise ValueError("facts[%d] verification_receipt 哈希无效" % index)
            if _is_approved_judgment(r, claim_id, int(fact.get("claim_version") or 0)):
                ok_receipt = True
            elif (
                r.get("id") in verified_against_links
                and _is_grounded_runner_receipt(r)
            ):
                ok_receipt = True
        if not ok_receipt:
            raise ValueError("facts[%d] status=verified 缺少绑定当前版本的独立核验回执" % index)


def _validate_authorized_withdrawal(source_project: str, entry: Mapping[str, Any]) -> Tuple[bool, str]:
    claim_id = str(entry.get("claim_id") or "")
    auth = entry.get("authorization")
    if not claim_id or not isinstance(auth, dict) or not _verify_record_digest(auth):
        return False, "withdrawal missing claim_id or hash-verifiable authorization"
    if not _is_approved_judgment(auth, claim_id):
        return False, "withdrawal authorization is not an approved human/external receipt for this claim"
    return True, ""


def _fact_pack_item(pack: Dict[str, Any], fact: Dict[str, Any], path: str) -> Dict[str, Any]:
    claim = str(fact.get("claim") or "").strip()
    claim_id = str(fact.get("claim_id") or "")
    source_project = str(pack.get("project_id") or Path(path).stem)
    identity = source_project + "\n" + claim_id
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()
    content_hash = _canonical_sha256({
        key: fact.get(key) for key in (
            "claim", "status", "scope", "conditions", "limitations",
            "evidence_classes", "evidence_ids", "statement_digest",
            "artifact_version", "release_policy",
        )
    })
    conditions = [str(c) for c in fact.get("conditions") or []]
    limitations = [str(x) for x in fact.get("limitations") or []]
    body = claim
    if conditions:
        body += "\n\n适用条件：" + "；".join(conditions)
    if limitations:
        body += "\n\n证据边界：" + "；".join(limitations)
    return {
        "id": "fact-" + digest[:12],
        "source": {
            "kind": "scientific_fact",
            "name": "科研事实包",
            "weight": 1.0,
            "fact_pack": path,
            "pack_schema": pack.get("schema"),
            "project_id": source_project,
            "claim_id": claim_id,
            "claim_version": fact.get("claim_version"),
            "statement_digest": fact.get("statement_digest"),
            "verification_authority": fact.get("verification_authority"),
            "status": str(fact.get("status") or ""),
            "evidence_classes": [str(c) for c in fact.get("evidence_classes") or []],
            "evidence_ids": [str(e) for e in fact.get("evidence_ids") or []],
            "scope": str(fact.get("scope") or ""),
            "conditions": conditions,
            "limitations": limitations,
        },
        "title": clean_text(claim, 300),
        "title_original": None,
        "summary": clean_text(body, 900),
        "content_excerpt": clean_text(body, 1500),
        "url": "resovo-fact-pack://%s/%s" % (source_project, claim_id),
        "url_page": path,
        "author": None,
        "published_at": pack.get("generated_at"),
        "fetched_at": iso(now_utc()),
        "lang": "zh",
        "category": "other",
        "tags": ["fact_pack"],
        "native": {"score": None, "score_kind": "fact_pack", "content_hash": content_hash},
        "query": {},
        "rank_score": 95.0,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
        "published_at_estimated": False,
    }


def find_affected_drafts(project_id: str, item_ids: Iterable[str], claim_id: str, text: str = "") -> List[Dict[str, str]]:
    """List drafts referencing a fact; never rewrite them."""
    drafts_dir = projects.project_dir(project_id) / "drafts"
    needles = [n for n in list(item_ids) + [claim_id] if n]
    affected: List[Dict[str, str]] = []
    if drafts_dir.is_dir():
        for fp in sorted(drafts_dir.glob("*.json")):
            try:
                raw = fp.read_text(encoding="utf-8")
                doc = json.loads(raw)
            except (OSError, ValueError):
                continue
            matched = [n for n in needles if n and n in raw]
            if not matched and text and str(text)[:24] in raw:
                matched = ["text:" + claim_id]
            if matched:
                affected.append({
                    "draft_file": "drafts/" + fp.name,
                    "draft_id": str(doc.get("id") or fp.stem) if isinstance(doc, dict) else fp.stem,
                    "matched_refs": matched[:5],
                    "review_status": "PENDING_OWNER_REVIEW",
                })
    return affected


def fact_pack_impact_report(project_id: str, *, write: bool = True) -> Dict[str, Any]:
    """Generate a read-only historical impact list for owner review (no auto-rewrite)."""
    existing = read_jsonl(project_id, "items.jsonl")
    entries = []
    for item in existing:
        src = item.get("source") or {}
        if src.get("kind") != "scientific_fact":
            continue
        affected = find_affected_drafts(
            project_id, [str(item.get("id"))], str(src.get("claim_id") or ""), str(item.get("summary") or "")
        )
        entries.append({
            "item_id": item.get("id"),
            "source_project": src.get("project_id"),
            "claim_id": src.get("claim_id"),
            "claim_version": src.get("claim_version"),
            "scope": src.get("scope"),
            "verification_authority": src.get("verification_authority"),
            "pack_schema": src.get("pack_schema"),
            "affected_drafts": affected,
            "review_status": "PENDING_OWNER_REVIEW",
        })
    report = {
        "project_id": project_id,
        "generated_at": iso(now_utc()),
        "mode": "impact_inventory_only_no_auto_rewrite",
        "item_count": len(entries),
        "items": entries,
    }
    if write:
        write_json(project_id, "fact-pack-impact-report.json", report)
    return report


def add_fact_pack(project_id: str, path: str) -> Dict[str, Any]:
    """Synchronize a scientific fact pack with strict source and withdrawal checks."""
    from . import research

    project = load_project(project_id)
    if (project.get("intake") or {}).get("status") != "confirmed":
        raise ValueError("任务卡尚未确认；先运行 folovo confirm-task " + project_id)
    pack_path = Path(path).expanduser()
    try:
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取科研事实包 %s：%s" % (pack_path, exc)) from exc
    if not isinstance(pack, dict) or pack.get("schema") not in (FACT_PACK_SCHEMA_V1, FACT_PACK_SCHEMA_V2):
        raise ValueError("不是受支持的科研事实包（resovo.scientific-fact-pack/1 或 /2）文档")

    is_v2 = pack.get("schema") == FACT_PACK_SCHEMA_V2
    facts = pack.get("facts")
    excluded = pack.get("excluded_unverified_claim_ids") or []
    withdrawals = pack.get("withdrawals") or []
    if not isinstance(facts, list) or not isinstance(excluded, list) or not isinstance(withdrawals, list):
        raise ValueError("科研事实包 facts/excluded_unverified_claim_ids/withdrawals 类型错误")
    if not facts and not excluded and not withdrawals:
        raise ValueError("科研事实包没有 facts、withdrawals 或明确排除项")

    for index, fact in enumerate(facts):
        if not isinstance(fact, dict):
            raise ValueError("facts[%d] 必须为对象" % index)
        for field in REQUIRED_FACT_FIELDS:
            if field not in fact:
                raise ValueError("facts[%d] 缺少必填字段 %s；事实包必须携带证据边界" % (index, field))
        if is_v2:
            _validate_v2_fact(str(pack.get("project_id") or ""), fact, index)

    if is_v2 and pack.get("pack_digest") is not None:
        expected_pack_digest = _canonical_sha256({
            "project_id": pack.get("project_id"),
            "generated_at": pack.get("generated_at"),
            "facts": facts,
            "withdrawals": withdrawals,
            "excluded_unverified_claim_ids": excluded,
        })
        if pack.get("pack_digest") != expected_pack_digest:
            raise ValueError("事实包 pack_digest 校验失败：包内容被篡改")

    existing_items = read_jsonl(project_id, "items.jsonl")
    source_project = str(pack.get("project_id") or "").strip()
    if not source_project and is_v2:
        raise ValueError("/2 事实包缺少来源项目 project_id")
    if not source_project:
        source_project = pack_path.stem

    replacements: Dict[Tuple[str, str], Dict[str, Any]] = {}
    withdrawn: set[Tuple[str, str]] = set()
    refused: List[Dict[str, str]] = []
    candidates: List[Dict[str, Any]] = []

    for fact in facts:
        status = str(fact.get("status") or "").lower()
        claim_id = str(fact.get("claim_id") or "")
        if not is_v2:
            candidates.append({
                "project_id": source_project,
                "claim_id": claim_id,
                "status": status,
                "scope": fact.get("scope"),
                "claim": fact.get("claim"),
                "reason": "legacy /1 pack lacks embedded evidence and receipt proofs; candidate display only",
            })
            refused.append({"claim_id": claim_id, "status": status,
                            "reason": "legacy /1 fact is candidate-only, not formal evidence"})
            continue
        if status not in FACT_PACK_ACCEPTED_STATUSES:
            candidates.append({
                "project_id": source_project,
                "claim_id": claim_id,
                "status": status,
                "scope": fact.get("scope"),
                "claim": fact.get("claim"),
                "reason": "status not established as supported/verified",
            })
            refused.append({"claim_id": claim_id, "status": status,
                            "reason": "only supported/verified claims with valid proof are evidence; existing items unchanged"})
            continue
        replacements[(source_project, claim_id)] = _fact_pack_item(pack, fact, str(pack_path))

    for entry in withdrawals:
        if not isinstance(entry, dict):
            refused.append({"claim_id": "", "status": "withdrawal", "reason": "malformed withdrawal entry"})
            continue
        ok, why = _validate_authorized_withdrawal(source_project, entry)
        cid = str(entry.get("claim_id") or "")
        if not is_v2 or not ok:
            refused.append({"claim_id": cid, "status": "withdrawal", "reason": why or "withdrawals require /2 schema"})
            continue
        withdrawn.add((source_project, cid))

    # Deduplicate candidate ledger idempotently by claim + content digest.
    old_candidates = read_jsonl(project_id, "fact-pack-candidates.jsonl")
    cand_keys = {
        (str(c.get("project_id")), str(c.get("claim_id")), _canonical_sha256(c.get("claim")))
        for c in old_candidates
    }
    new_candidates_added = 0
    for c in candidates:
        key = (str(c.get("project_id")), str(c.get("claim_id")), _canonical_sha256(c.get("claim")))
        if key not in cand_keys:
            old_candidates.append(c)
            cand_keys.add(key)
            new_candidates_added += 1

    def current_key(item: Dict[str, Any]) -> Tuple[str, str]:
        source = item.get("source") or {}
        if source.get("kind") != "scientific_fact":
            return "", ""
        return str(source.get("project_id") or ""), str(source.get("claim_id") or "")

    history = read_jsonl(project_id, "fact-pack-history.jsonl")
    items: List[Dict[str, Any]] = []
    added: List[Dict[str, Any]] = []
    updated: List[Dict[str, Any]] = []
    unchanged: List[Dict[str, Any]] = []
    retracted: List[str] = []
    affected_drafts: List[Dict[str, Any]] = []
    handled: set[Tuple[str, str]] = set()

    for old in existing_items:
        key = current_key(old)
        if key in withdrawn:
            impacted = find_affected_drafts(
                project_id, [str(old.get("id"))], key[1], str(old.get("summary") or "")
            )
            affected_drafts.extend(impacted)
            retracted.append(key[1])
            history.append({
                "event": "retracted",
                "reason": "authorized_withdrawal",
                "at": pack.get("generated_at"),
                "affected_drafts": impacted,
                "item": old,
            })
            continue
        if key in replacements:
            handled.add(key)
            new = replacements[key]
            if (old.get("native") or {}).get("content_hash") == (new.get("native") or {}).get("content_hash"):
                items.append(old)
                unchanged.append(old)
            else:
                history.append({"event": "superseded", "at": pack.get("generated_at"), "item": old,
                                "replacement_id": new["id"]})
                items.append(new)
                updated.append(new)
            continue
        items.append(old)

    for key, item in replacements.items():
        if key not in handled and key not in withdrawn:
            items.append(item)
            added.append(item)

    # Persist ledgers only after all validation succeeded (invalid packs write nothing).
    if candidates:
        write_jsonl(project_id, "fact-pack-candidates.jsonl", old_candidates)
    if history:
        write_jsonl(project_id, "fact-pack-history.jsonl", history)
    if affected_drafts:
        write_json(project_id, "fact-pack-last-retraction-impact.json", {
            "pack": str(pack_path), "at": pack.get("generated_at"),
            "retracted_claim_ids": sorted(set(retracted)), "affected_drafts": affected_drafts,
            "policy": "flag_for_owner_review_only; historical drafts are never rewritten automatically",
        })

    regular_items = [i for i in items if (i.get("source") or {}).get("kind") != "scientific_fact"]
    scientific_items = [i for i in items if (i.get("source") or {}).get("kind") == "scientific_fact"]
    items = research.dedupe(regular_items) + scientific_items
    research._assign_evidence(items)
    write_jsonl(project_id, "items.jsonl", items)
    entities = research._entities_from_items(project, items)
    write_json(project_id, "entities.json", entities)
    facts_out = research._facts_from_items(items, entities)
    write_jsonl(project_id, "facts.jsonl", facts_out)
    cov = research.coverage(project_id)
    write_json(project_id, "coverage.json", cov)
    research._db_save_research(project_id, items, facts_out, entities)
    return {
        "added": len(added), "updated": len(updated), "unchanged": len(unchanged),
        "retracted": sorted(set(retracted)), "refused": refused,
        "candidates": len(candidates), "new_candidates": new_candidates_added,
        "candidate_items": candidates,
        "affected_drafts": affected_drafts,
        "candidate_only": bool(candidates and not added and not updated and not withdrawn),
        "fact_pack": pack.get("generated_at"), "pack_schema": pack.get("schema"),
        "items": len(items), "coverage": cov,
    }
