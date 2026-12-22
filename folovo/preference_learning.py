"""Local, user-owned incremental preference learning for My Voice / My Taste (FOL-02).

Stores feedback locally under ``<workspace>/.folovo/preferences/`` (never centralized)
and synthesizes portable overlays (``my-voice-learned.json``, ``my-taste-learned.json``).
Strictly separates ``personal_preference``, ``objective_fact``, and ``domain_rule``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import knowledge
from .file_lock import FileLock

SCHEMA = "folovo.preference-learning/1"
VALID_KINDS: Tuple[str, ...] = ("voice", "taste")
VALID_DECISIONS: Tuple[str, ...] = ("accepted", "edited", "rejected")
VALID_CATEGORIES: Tuple[str, ...] = ("objective_fact", "personal_preference", "domain_rule")

EVENTS_FILE = "feedback-events.jsonl"
VOICE_OVERLAY_FILE = "my-voice-learned.json"
TASTE_OVERLAY_FILE = "my-taste-learned.json"

_FILLER_VOCAB: Tuple[str, ...] = (
    "持续赋能", "不断提升", "赋能", "助力", "打造", "闭环", "抓手", "全链路",
    "端到端", "护城河", "无缝", "一站式", "强大", "领先", "值得注意的是",
    "综上所述", "总而言之", "降本增效", "提质增效",
    "empower", "leverage", "seamless", "robust", "cutting-edge",
    "best-in-class", "game-changer", "synergy", "unlock",
)
_ANALYTICAL_MARKERS: Tuple[str, ...] = (
    "结论", "核心判断", "数据", "证据", "反例", "边界", "风险", "对比", "下一步",
    "Takeaway", "Evidence", "Counter-evidence", "Boundary", "Next Step", "Methodology",
)
_HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,4}\s+(.+?)\s*$")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?；;\n]+")


def load_learned_voice_prompt(store_dir: Optional[str | Path] = None) -> str:
    """Read local ``my-voice-learned.json`` overlay and format concise prompt guidance (empty if absent)."""
    root = _resolve_store(store_dir)
    path = root / VOICE_OVERLAY_FILE
    if not path.is_file():
        return ""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(doc, dict):
        return ""
    lines: List[str] = []
    avoided = [str(x.get("expression") or "").strip() for x in (doc.get("avoided_expressions") or []) if isinstance(x, dict)]
    avoided = [x for x in avoided if x][:12]
    if avoided:
        lines.append("用户已学习禁词/避讳表达（禁止使用）：" + "、".join(avoided))
    structs = [str(x.get("structure") or "").strip() for x in (doc.get("preferred_structures") or []) if isinstance(x, dict)]
    structs = [x for x in structs if x][:8]
    if structs:
        lines.append("用户偏好结构：" + "、".join(structs))
    rejected = [str(x.get("pattern") or "").strip() for x in (doc.get("rejected_patterns") or []) if isinstance(x, dict)]
    rejected = [x for x in rejected if x][:6]
    if rejected:
        lines.append("用户明确拒绝的写法：" + "；".join(rejected))
    return "\n".join(lines)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolve_store(store_dir: Optional[str | Path]) -> Path:
    if store_dir is None or not str(store_dir).strip():
        return (Path.cwd() / ".folovo" / "preferences").resolve()
    return Path(store_dir).expanduser().resolve()


def _lock(root: Path) -> FileLock:
    return FileLock(root / "preferences.lock")


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        for key in ("markdown", "text", "content", "body"):
            if isinstance(value.get(key), str):
                return value[key]
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _as_mapping(value: Any) -> Dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
        return {"raw": stripped}
    return {}


def _voice_diff(before: Any, after: Any, decision: str) -> Dict[str, Any]:
    old_t, new_t = _as_text(before), _as_text(after)
    old_len, new_len = len(old_t.strip()), len(new_t.strip())
    delta = new_len - old_len
    ratio = round(new_len / float(old_len), 3) if old_len > 0 else (1.0 if new_len == 0 else 2.0)
    old_l, new_l = old_t.lower(), new_t.lower()

    deleted_fillers = [t for t in _FILLER_VOCAB if t.lower() in old_l and t.lower() not in new_l]
    old_clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(old_t) if 3 <= len(c.strip()) <= 48]
    deleted_phrases: List[str] = []
    for clause in old_clauses:
        if clause.lower() not in new_l and clause not in deleted_phrases:
            deleted_phrases.append(clause)
        if len(deleted_phrases) >= 8:
            break

    old_h = {m.group(1).strip() for m in _HEADING_RE.finditer(old_t)}
    added_sections = [m.group(1).strip() for m in _HEADING_RE.finditer(new_t) if m.group(1).strip() not in old_h]
    for marker in _ANALYTICAL_MARKERS:
        if marker.lower() in new_l and marker.lower() not in old_l and marker not in added_sections:
            added_sections.append(marker)

    changes: List[str] = []
    if "|" in new_t and "|" not in old_t:
        changes.append("added_table")
    if re.search(r"(?m)^\s*[-*]\s+", new_t) and not re.search(r"(?m)^\s*[-*]\s+", old_t):
        changes.append("added_bullet_list")
    if old_len >= 80 and delta <= -int(old_len * 0.15):
        changes.append("tightened_length")
    elif old_len > 0 and delta >= int(old_len * 0.2):
        changes.append("expanded_detail")

    rejected: List[str] = []
    if decision == "rejected":
        rejected = [t for t in _FILLER_VOCAB if t.lower() in old_l] or (old_clauses[:1] if old_clauses else [])

    return {
        "length_before": old_len, "length_after": new_len, "length_delta": delta, "length_ratio": ratio,
        "deleted_filler_words": deleted_fillers, "deleted_phrases": deleted_phrases,
        "added_sections": added_sections[:10], "structural_changes": changes, "rejected_patterns": rejected[:6],
    }


def _extract_visual_tokens(obj: Mapping[str, Any]) -> Dict[str, Any]:
    s2 = obj.get("stage_2_palette") if isinstance(obj.get("stage_2_palette"), Mapping) else {}
    s1 = obj.get("stage_1_style") if isinstance(obj.get("stage_1_style"), Mapping) else {}
    palette = str(obj.get("theme") or obj.get("palette") or s2.get("theme") or "").strip()
    style = str(obj.get("style") or s1.get("style") or "").strip()
    rhythm = str(obj.get("rhythm") or "").strip()
    layouts: List[str] = [str(obj.get(k) or "").strip() for k in ("layout", "route") if str(obj.get(k) or "").strip()]
    for slide in obj.get("slides") or []:
        if isinstance(slide, Mapping):
            val = str(slide.get("layout") or slide.get("route") or "").strip()
            if val:
                layouts.append(val)
    for route_row in obj.get("stage_3_page_routes") or []:
        if isinstance(route_row, Mapping) and str(route_row.get("route") or "").strip():
            layouts.append(str(route_row["route"]).strip())
    return {"palette": palette, "style": style, "rhythm": rhythm, "layouts": layouts}


def _taste_diff(before: Any, after: Any, decision: str) -> Dict[str, Any]:
    old_tok = _extract_visual_tokens(_as_mapping(before))
    new_tok = _extract_visual_tokens(_as_mapping(after))
    swap = lambda k: ({"from": old_tok[k], "to": new_tok[k]}
                      if old_tok[k] != new_tok[k] and (old_tok[k] or new_tok[k]) else None)
    palette_swap, style_swap, rhythm_swap = swap("palette"), swap("style"), swap("rhythm")
    layout_swaps: List[Dict[str, str]] = []
    for idx in range(max(len(old_tok["layouts"]), len(new_tok["layouts"]))):
        prev_l = old_tok["layouts"][idx] if idx < len(old_tok["layouts"]) else ""
        next_l = new_tok["layouts"][idx] if idx < len(new_tok["layouts"]) else ""
        if prev_l != next_l and (prev_l or next_l):
            layout_swaps.append({"from": prev_l, "to": next_l})

    accepted_tokens = {
        "palette": new_tok["palette"] or (old_tok["palette"] if decision == "accepted" else ""),
        "style": new_tok["style"] or (old_tok["style"] if decision == "accepted" else ""),
        "layouts": list(dict.fromkeys(new_tok["layouts"] or (old_tok["layouts"] if decision == "accepted" else []))),
    }
    rejected_tokens: List[Dict[str, str]] = []
    if decision == "rejected":
        if old_tok["palette"]:
            rejected_tokens.append({"kind": "palette", "value": old_tok["palette"]})
        if old_tok["style"]:
            rejected_tokens.append({"kind": "style", "value": old_tok["style"]})
        for lay in dict.fromkeys(old_tok["layouts"]):
            rejected_tokens.append({"kind": "layout", "value": lay})
    else:
        if palette_swap and palette_swap["from"]:
            rejected_tokens.append({"kind": "palette", "value": palette_swap["from"]})
        if style_swap and style_swap["from"]:
            rejected_tokens.append({"kind": "style", "value": style_swap["from"]})
        for sw in layout_swaps:
            if sw["from"]:
                rejected_tokens.append({"kind": "layout", "value": sw["from"]})

    return {
        "palette_swap": palette_swap, "style_swap": style_swap, "rhythm_swap": rhythm_swap,
        "layout_swaps": layout_swaps, "accepted_tokens": accepted_tokens, "rejected_tokens": rejected_tokens,
    }


def compute_edit_diff(kind: str, before: Any, after: Any, *, decision: str = "edited") -> Dict[str, Any]:
    if kind == "voice":
        return _voice_diff(before, after, decision)
    if kind == "taste":
        return _taste_diff(before, after, decision)
    raise ValueError(f"unknown feedback kind: {kind!r}")


def _read_raw_records(root: Path) -> List[Dict[str, Any]]:
    path = root / EVENTS_FILE
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _active_events(records: Sequence[Mapping[str, Any]]) -> Tuple[List[Dict[str, Any]], set]:
    rolled_back = {str(r.get("target_event_id") or "") for r in records
                   if r.get("record_type") == "rollback" and r.get("target_event_id")}
    active = [dict(r) for r in records if r.get("record_type") == "feedback_event" and r.get("event_id") not in rolled_back]
    return active, rolled_back


def record_edit_feedback(
    store_dir: Optional[str | Path],
    *,
    kind: str,
    before: Any,
    after: Any,
    decision: str,
    reason: str = "",
    artifact_ref: str = "",
    category: str = "personal_preference",
) -> Dict[str, Any]:
    """Append a structured voice/taste edit feedback event to local JSONL storage."""
    k, d, c = str(kind or "").strip().lower(), str(decision or "").strip().lower(), str(category or "personal_preference").strip().lower()
    if k not in VALID_KINDS:
        raise ValueError(f"kind must be one of {VALID_KINDS}, got {kind!r}")
    if d not in VALID_DECISIONS:
        raise ValueError(f"decision must be one of {VALID_DECISIONS}, got {decision!r}")
    if c not in VALID_CATEGORIES:
        raise ValueError(f"category must be one of {VALID_CATEGORIES}, got {category!r}")

    root = _resolve_store(store_dir)
    root.mkdir(parents=True, exist_ok=True)
    ts = _utc_now()
    diff = compute_edit_diff(k, before, after, decision=d)
    seed = json.dumps({"ts": ts, "nonce": secrets.token_hex(6), "kind": k, "decision": d, "category": c,
                       "artifact_ref": artifact_ref, "diff": diff}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    event = {
        "schema": SCHEMA, "record_type": "feedback_event",
        "event_id": f"fb-{k}-{hashlib.sha256(seed).hexdigest()[:12]}",
        "created_at": ts, "kind": k, "decision": d, "category": c,
        "reason": str(reason or "").strip(), "artifact_ref": str(artifact_ref or "").strip(),
        "diff": diff, "mutates_global_domain_rules": False,
    }
    with _lock(root):
        with (root / EVENTS_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def _rank_bucket(bucket: Mapping[str, List[str]], key_name: str) -> List[Dict[str, Any]]:
    rows = []
    for item, eids in bucket.items():
        uniq = list(dict.fromkeys(eids))
        rows.append({key_name: item, "count": len(uniq),
                     "confidence": round(min(0.95, 0.45 + 0.15 * len(uniq)), 2), "event_ids": uniq})
    rows.sort(key=lambda r: (-r["count"], str(r[key_name])))
    return rows


def synthesize_profile(store_dir: Optional[str | Path]) -> Dict[str, Any]:
    """Aggregate active personal_preference events into portable learned overlays."""
    root = _resolve_store(store_dir)
    root.mkdir(parents=True, exist_ok=True)
    with _lock(root):
        active, rolled_back = _active_events(_read_raw_records(root))
        avoided_expr: Dict[str, List[str]] = defaultdict(list)
        pref_struct: Dict[str, List[str]] = defaultdict(list)
        voice_rej: Dict[str, List[str]] = defaultdict(list)
        length_deltas: List[int] = []
        length_ratios: List[float] = []
        voice_eids: List[str] = []

        pref_palettes: Dict[str, List[str]] = defaultdict(list)
        pref_styles: Dict[str, List[str]] = defaultdict(list)
        pref_layouts: Dict[str, List[str]] = defaultdict(list)
        taste_rej: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        taste_eids: List[str] = []
        isolated_facts: List[str] = []
        domain_rule_obs: List[Dict[str, Any]] = []

        for ev in active:
            eid, cat = str(ev.get("event_id") or ""), str(ev.get("category") or "personal_preference")
            if cat == "objective_fact":
                isolated_facts.append(eid)
                continue
            if cat == "domain_rule":
                domain_rule_obs.append({"event_id": eid, "kind": ev.get("kind"),
                                        "reason": ev.get("reason") or "", "applied_to_global_rules": False})
                continue
            diff = ev.get("diff") or {}
            if ev.get("kind") == "voice":
                voice_eids.append(eid)
                for expr in diff.get("deleted_filler_words") or []:
                    avoided_expr[str(expr)].append(eid)
                for phrase in diff.get("deleted_phrases") or []:
                    if len(str(phrase)) <= 24:
                        avoided_expr[str(phrase)].append(eid)
                for sec in (diff.get("added_sections") or []) + (diff.get("structural_changes") or []):
                    pref_struct[str(sec)].append(eid)
                for pat in diff.get("rejected_patterns") or []:
                    voice_rej[str(pat)].append(eid)
                if ev.get("decision") == "edited":
                    length_deltas.append(int(diff.get("length_delta") or 0))
                    length_ratios.append(float(diff.get("length_ratio") or 1.0))
            elif ev.get("kind") == "taste":
                taste_eids.append(eid)
                acc = diff.get("accepted_tokens") or {}
                if ev.get("decision") in ("accepted", "edited"):
                    if acc.get("palette"):
                        pref_palettes[str(acc["palette"])].append(eid)
                    if acc.get("style"):
                        pref_styles[str(acc["style"])].append(eid)
                    for lay in acc.get("layouts") or []:
                        pref_layouts[str(lay)].append(eid)
                for rej in diff.get("rejected_tokens") or []:
                    if isinstance(rej, Mapping) and rej.get("value"):
                        taste_rej[(str(rej.get("kind") or "pattern"), str(rej["value"]))].append(eid)

        avg_delta = round(sum(length_deltas) / float(len(length_deltas)), 1) if length_deltas else 0.0
        avg_ratio = round(sum(length_ratios) / float(len(length_ratios)), 3) if length_ratios else 1.0
        tendency = "concise" if (length_ratios and avg_ratio < 0.88) else ("detailed" if (length_ratios and avg_ratio > 1.15) else "neutral")
        ts = _utc_now()

        voice_overlay = {
            "schema": SCHEMA, "profile_kind": "my-voice-learned", "updated_at": ts,
            "event_count": len(voice_eids), "provenance_event_ids": voice_eids,
            "avoided_expressions": _rank_bucket(avoided_expr, "expression"),
            "preferred_structures": _rank_bucket(pref_struct, "structure"),
            "rejected_patterns": _rank_bucket(voice_rej, "pattern"),
            "length_tendency": {"samples": len(length_deltas), "avg_delta": avg_delta, "avg_ratio": avg_ratio, "preference": tendency},
            "boundary": "Personal learned overlay only; never overrides factual accuracy or global domain rules.",
        }
        taste_rej_rows = sorted(
            [{"kind": k_pair[0], "value": k_pair[1], "count": len(dict.fromkeys(eids)),
              "confidence": round(min(0.95, 0.45 + 0.15 * len(dict.fromkeys(eids))), 2),
              "event_ids": list(dict.fromkeys(eids))} for k_pair, eids in taste_rej.items()],
            key=lambda r: (-r["count"], r["kind"], r["value"]),
        )
        taste_overlay = {
            "schema": SCHEMA, "profile_kind": "my-taste-learned", "updated_at": ts,
            "event_count": len(taste_eids), "provenance_event_ids": taste_eids,
            "preferred_palettes": _rank_bucket(pref_palettes, "value"),
            "preferred_styles": _rank_bucket(pref_styles, "value"),
            "preferred_layouts": _rank_bucket(pref_layouts, "value"),
            "rejected_patterns": taste_rej_rows,
            "boundary": "Personal visual taste overlay only; mechanical legibility and audit gates remain separate.",
        }
        voice_path, taste_path = root / VOICE_OVERLAY_FILE, root / TASTE_OVERLAY_FILE
        _atomic_write_json(voice_path, voice_overlay)
        _atomic_write_json(taste_path, taste_overlay)

    return {
        "schema": SCHEMA, "store_dir": str(root),
        "voice_overlay_path": str(voice_path), "taste_overlay_path": str(taste_path),
        "voice_overlay": voice_overlay, "taste_overlay": taste_overlay,
        "active_events": len(active), "rolled_back_events": len(rolled_back),
        "isolated": {
            "objective_fact_event_ids": isolated_facts,
            "domain_rule_observations": domain_rule_obs,
            "global_domain_rules_mutated": False,
        },
    }


def rollback_event(store_dir: Optional[str | Path], event_id: str, *, reason: str = "") -> Dict[str, Any]:
    """Tombstone one feedback event and re-synthesize clean voice/taste overlays."""
    target = str(event_id or "").strip()
    if not target:
        raise ValueError("rollback_event requires event_id")
    root = _resolve_store(store_dir)
    with _lock(root):
        active, rolled_back = _active_events(_read_raw_records(root))
        if target in rolled_back:
            raise ValueError(f"event already rolled back: {target}")
        if not any(ev.get("event_id") == target for ev in active):
            raise ValueError(f"feedback event not found: {target}")
        tombstone = {"schema": SCHEMA, "record_type": "rollback", "target_event_id": target,
                     "created_at": _utc_now(), "reason": str(reason or "user_requested_rollback").strip()}
        with (root / EVENTS_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(tombstone, ensure_ascii=False) + "\n")
    synthesis = synthesize_profile(root)
    return {"schema": SCHEMA, "rolled_back_event_id": target, "active_events": synthesis["active_events"],
            "rolled_back_events": synthesis["rolled_back_events"], "synthesis": synthesis}


def _inspect_manifest_modules(env: Optional[Mapping[str, str]]) -> Dict[str, Any]:
    keys = ("FOLOVO_MYVOICE_HOME", "OVO_MYVOICE_HOME", "MYVOICE_HOME",
            "FOLOVO_MYTASTE_HOME", "OVO_MYTASTE_HOME", "MYTASTE_HOME")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        if env is not None:
            for k in keys:
                if k in env and env[k] is not None:
                    os.environ[k] = str(env[k])
                else:
                    os.environ.pop(k, None)
        modules: Dict[str, Dict[str, Any]] = {}
        for mod_name in knowledge.MYTASTE_MODULES:
            rec = knowledge.load_voice_module(mod_name)
            modules[mod_name] = {
                "kind": knowledge.module_kind(mod_name), "available": bool(rec.get("available")),
                "home": str(rec.get("home") or ""), "manifest_path": str(rec.get("manifest_path") or ""),
                "manifest_sha256": str(rec.get("manifest_sha256") or ""), "entry_sha256": str(rec.get("entry_sha256") or ""),
                "manifest_version": str(rec.get("manifest_version") or ""), "module_version": str(rec.get("module_version") or ""),
            }
    finally:
        if env is not None:
            for k, val in saved.items():
                if val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = val
    v_avail = [m for m in modules.values() if m["kind"] == "voice" and m["available"]]
    t_avail = [m for m in modules.values() if m["kind"] == "taste" and m["available"]]
    if v_avail and t_avail:
        mode = "split" if {m["manifest_path"] or m["home"] for m in v_avail}.isdisjoint(
            {m["manifest_path"] or m["home"] for m in t_avail}) else "combined"
    elif v_avail or t_avail:
        mode = "partial"
    else:
        mode = "builtin_only"
    return {"capability_mode": mode, "modules": modules}


def inspect_preference_status(
    store_dir: Optional[str | Path], *, env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Diagnostic combining active split My Voice / My Taste manifests and learned overlays."""
    root = _resolve_store(store_dir)
    records = _read_raw_records(root)
    active, rolled_back = _active_events(records)
    manifest_info = _inspect_manifest_modules(env)
    v_file, t_file = root / VOICE_OVERLAY_FILE, root / TASTE_OVERLAY_FILE
    v_data = json.loads(v_file.read_text(encoding="utf-8")) if v_file.is_file() else {}
    t_data = json.loads(t_file.read_text(encoding="utf-8")) if t_file.is_file() else {}
    return {
        "schema": SCHEMA, "store_dir": str(root), "capability_mode": manifest_info["capability_mode"],
        "manifests": manifest_info["modules"],
        "events": {
            "total_records": len(records), "active_events": len(active), "rolled_back_events": len(rolled_back),
            "by_category": {c: sum(1 for ev in active if ev.get("category") == c) for c in VALID_CATEGORIES},
        },
        "learned_overlays": {
            "voice": {"path": str(v_file), "exists": v_file.is_file(), "event_count": int(v_data.get("event_count") or 0),
                      "avoided_expressions": len(v_data.get("avoided_expressions") or []),
                      "preferred_structures": len(v_data.get("preferred_structures") or [])},
            "taste": {"path": str(t_file), "exists": t_file.is_file(), "event_count": int(t_data.get("event_count") or 0),
                      "preferred_palettes": len(t_data.get("preferred_palettes") or []),
                      "preferred_styles": len(t_data.get("preferred_styles") or []),
                      "preferred_layouts": len(t_data.get("preferred_layouts") or [])},
        },
    }


def handle_mcp(arguments: Mapping[str, Any]) -> Dict[str, Any]:
    action = str(arguments.get("action") or "status").strip().lower()
    store_dir = arguments.get("store_dir") or None
    if action == "record_feedback":
        return record_edit_feedback(
            store_dir, kind=str(arguments.get("kind") or "voice"),
            before=arguments.get("before", ""), after=arguments.get("after", ""),
            decision=str(arguments.get("decision") or "edited"), reason=str(arguments.get("reason") or ""),
            artifact_ref=str(arguments.get("artifact_ref") or ""),
            category=str(arguments.get("category") or "personal_preference"),
        )
    if action == "synthesize":
        return synthesize_profile(store_dir)
    if action == "rollback":
        return rollback_event(store_dir, str(arguments.get("event_id") or ""), reason=str(arguments.get("reason") or ""))
    if action == "status":
        return inspect_preference_status(store_dir)
    raise ValueError(f"unknown preference_learning action: {action!r}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m folovo.preference_learning")
    parser.add_argument("--store-dir", default="")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_rec = sub.add_parser("record")
    p_rec.add_argument("--kind", choices=VALID_KINDS, required=True)
    p_rec.add_argument("--decision", choices=VALID_DECISIONS, default="edited")
    p_rec.add_argument("--category", choices=VALID_CATEGORIES, default="personal_preference")
    p_rec.add_argument("--before", required=True)
    p_rec.add_argument("--after", default="")
    p_rec.add_argument("--reason", default="")
    p_rec.add_argument("--artifact-ref", default="")
    sub.add_parser("synthesize")
    sub.add_parser("status")
    p_rb = sub.add_parser("rollback")
    p_rb.add_argument("event_id")
    p_rb.add_argument("--reason", default="")
    args = parser.parse_args(argv)
    store = args.store_dir or None
    if args.cmd == "record":
        out = record_edit_feedback(store, kind=args.kind, before=args.before, after=args.after,
                                   decision=args.decision, reason=args.reason,
                                   artifact_ref=args.artifact_ref, category=args.category)
    elif args.cmd == "synthesize":
        out = synthesize_profile(store)
    elif args.cmd == "rollback":
        out = rollback_event(store, args.event_id, reason=args.reason)
    else:
        out = inspect_preference_status(store)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
