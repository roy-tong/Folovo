"""Portable host-planning protocol. Product adapters supply facts, choices and execution gates."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def instant(value):
    if not isinstance(value, str):
        raise ValueError("expected an ISO timestamp with timezone")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("window needs an explicit timezone")
    return stamp


def window_state(window, now):
    if window is None:
        return "open"
    if not isinstance(window, dict):
        raise ValueError("window requires start and end")
    start, end = instant(window.get("start")), instant(window.get("end"))
    if start >= end:
        raise ValueError("window end must follow start")
    return "before" if now < start else "expired" if now >= end else "open"


def _text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing nonempty " + key)
    return value.strip()


def _pairs(items, catalog):
    if not isinstance(items, list):
        raise ValueError("conflicts must be pairs of catalog IDs")
    for pair in items:
        if (not isinstance(pair, list) or len(pair) != 2 or
                any(not isinstance(k, str) or k not in catalog for k in pair) or pair[0] == pair[1]):
            raise ValueError("invalid conflict pair")
    return items


def _validate(proposal, req):
    if not isinstance(proposal, dict) or proposal.get("basis") != req["basis"]:
        raise ValueError("stale decision; request current choices")
    plan = {k: _text(proposal, k) for k in ("producer_id", "decision", "reason", "alternative", "revisit_when")}
    decision, phases = plan["decision"], proposal.get("phases")
    if decision not in ("plan", "wait", "stop") or not isinstance(phases, list) or bool(phases) != (decision == "plan"):
        raise ValueError("plan needs phases; wait/stop require an empty list")
    wake = proposal.get("wake_at")
    if wake is not None:
        at = instant(wake)
        if decision != "wait" or at <= instant(req["issued_at"]) or (req["window"] and at > instant(req["window"]["end"])):
            raise ValueError("wake_at must be a future instant within the planning window")
        plan["wake_at"] = wake
    cards = req["catalog"]
    tensions = proposal.get("tensions", [])
    if not isinstance(tensions, list) or any(not isinstance(t, dict) for t in tensions):
        raise ValueError("invalid tensions")
    plan["tensions"] = [{"choices": _pairs([t.get("choices")], cards)[0], "reason": _text(t, "reason")} for t in tensions]
    conflicts = req["conflicts"] + [t["choices"] for t in plan["tensions"]]
    plan["phases"] = []
    for i, phase in enumerate(phases):
        if not isinstance(phase, dict):
            raise ValueError("invalid phase")
        record = {k: _text(phase, k) for k in ("scope", "start_when", "rationale", "observe", "stop_if")}
        if (record["start_when"] == "now") != (i == 0):
            raise ValueError("only the current phase starts now")
        choices = phase.get("choices")
        if (not isinstance(choices, list) or not choices or any(not isinstance(k, str) or k not in cards for k in choices)
                or len(set(choices)) != len(choices)):
            raise ValueError("phase needs distinct catalog IDs")
        if i == 0 and any(not cards[k]["available"] for k in choices):
            raise ValueError("current choice is unavailable")
        if any(set(pair).issubset(choices) for pair in conflicts):
            raise ValueError("same-phase choices conflict")
        plan["phases"].append(dict(record, choices=choices))
    return dict(plan, basis=req["basis"], decision_id="plan-" + fingerprint([req["basis"], plan])[:24])


def decide(path, scope, snapshot, planning=None, *, now=None):
    """Read/revalidate the product snapshot under the planning lock; only a proposal writes a revision."""
    planning = {} if planning is None else planning
    if not isinstance(planning, dict) or set(planning) - {"window", "slots", "conflicts", "observations", "proposal"}:
        raise ValueError("invalid strategy planning document")
    path = Path(path)
    write = "proposal" in planning
    db = sqlite3.connect(str(path) if write or path.exists() else ":memory:", timeout=10)
    with closing(db), db:
        if write:
            db.execute("BEGIN IMMEDIATE")
        if write or not db.execute("SELECT 1 FROM sqlite_master WHERE name='revisions'").fetchone():
            db.execute("CREATE TABLE IF NOT EXISTS revisions(scope TEXT, seq INTEGER, document TEXT, PRIMARY KEY(scope,seq))")
        history = [json.loads(r[0]) for r in db.execute("SELECT document FROM revisions WHERE scope=? ORDER BY seq", (scope,))]
        last = history[-1] if history else {}
        settings = dict(last.get("settings", {}))
        settings.update({k: v for k, v in planning.items() if k != "proposal"})
        facts, cards = snapshot()
        stamp = now or datetime.now(timezone.utc)
        window = settings.get("window")
        state = window_state(window, stamp)
        slots = settings.get("slots", {})
        if not isinstance(slots, dict):
            raise ValueError("slots must map choice IDs to windows")
        for key, slot in slots.items():
            if "slots" in planning and key not in cards:
                raise ValueError("unknown slot " + key)
            window_state(slot, stamp)
        catalog = {k: dict(row, available=bool(row["eligible"] and state == "open" and window_state(slots.get(k), stamp) == "open"))
                   for k, row in cards.items()}
        conflicts = settings.get("conflicts", [])
        if "conflicts" in planning:
            _pairs(conflicts, cards)
        else:
            conflicts = [pair for pair in conflicts if all(k in cards for k in pair)]
        observations = settings.get("observations", {})
        if not isinstance(observations, dict):
            raise ValueError("observations must be an object")
        if observations.get("for_decision") and observations["for_decision"] not in {r["plan"]["decision_id"] for r in history}:
            raise ValueError("observations refer to an unknown decision")
        context = dict(scope=scope, facts=facts, catalog=catalog, window=window, window_state=state,
                       slots=slots, conflicts=conflicts, observations=observations)
        context_hash = fingerprint(context)
        previous = last.get("plan")
        usage = {}
        for revision in history:
            for i, phase in enumerate(revision["plan"]["phases"]):
                for choice in phase["choices"]:
                    counter = usage.setdefault(choice, {"chosen_now": 0, "proposed_later": 0})
                    counter["chosen_now" if i == 0 else "proposed_later"] += 1
        req = dict(context, previous=previous, issued_at=stamp.isoformat(), usage=usage, revision=len(history), basis=fingerprint([context_hash, len(history)]),
                   instruction="Compare all eligible alternatives against waiting. Return basis, producer_id, decision "
                   "(plan/wait/stop), reason, alternative, revisit_when, optional tensions [{choices,reason}], and phases. "
                   "Each phase needs scope,start_when,choices,rationale,observe,stop_if. Only the first starts now. "
                   "For wait you can return wake_at within the window. New evidence or a changed window requires a new decision. No phase authorizes execution.")
        active = previous if last.get("fingerprint") == context_hash else None
        if active and active.get("wake_at") and instant(active["wake_at"]) <= stamp:
            active = None
        if write:
            p = planning["proposal"]
            if active and isinstance(p, dict) and p.get("basis") == previous["basis"]:
                if _validate(p, dict(req, basis=previous["basis"])) != previous:
                    raise ValueError("revision already superseded; replan")
            else:
                active = _validate(p, req)
                entry = dict(plan=active, settings=settings, fingerprint=context_hash)
                db.execute("INSERT INTO revisions VALUES (?,?,?)", (scope, len(history)+1, json.dumps(entry)))
        return dict(request=req, plan=active, status=active["decision"] if active else "awaiting_host",
                    current_choices=active["phases"][0]["choices"] if active and active["phases"] else [],
                    execution_authorized=False)


def registered(path, scope):
    path = Path(path)
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path)) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='revisions'").fetchone()
        return bool(exists and db.execute("SELECT 1 FROM revisions WHERE scope=? LIMIT 1", (scope,)).fetchone())
