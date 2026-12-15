"""Due-time monitoring for delegated and managed content projects.

A watch does not generate content by itself; it tells the host which project is
due and what the next action is. That keeps the managed mode honest: the host
still performs model work, while Folovo owns the schedule, state and audit.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import agent, projects, research, store
from .file_lock import FileLock

SCHEMA = "folovo.watch/1"
WATCH_FILE = "watches.json"


def _path() -> Path:
    return store.default_db_path().parent / WATCH_FILE


def _lock() -> FileLock:
    path = _path()
    return FileLock(path.parent / (WATCH_FILE + ".lock"))


def _now(value: Optional[str] = None) -> datetime:
    if value:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def _load() -> Dict[str, Any]:
    path = _path()
    if not path.is_file():
        return {"schema": SCHEMA, "watches": {}}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError("watch file has an unknown schema")
    doc.setdefault("watches", {})
    return doc


def _save(doc: Dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{WATCH_FILE}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def create(project_id: str, *, interval_hours: float, by: str,
           now: Optional[str] = None) -> Dict[str, Any]:
    if not str(by or "").strip():
        raise ValueError("a watch needs a named owner")
    if float(interval_hours) <= 0:
        raise ValueError("interval_hours must be positive")
    projects.load_project(project_id)
    with _lock():
        doc = _load()
        stamp = _now(now)
        row = {
            "project_id": project_id,
            "interval_hours": float(interval_hours),
            "owner": str(by).strip(),
            "status": "active",
            "created_at": stamp.isoformat(timespec="seconds"),
            "next_due": stamp.isoformat(timespec="seconds"),
            "last_run": None,
            "runs": [],
        }
        doc["watches"][project_id] = row
        _save(doc)
        return row


def status(project_id: str = "", *, now: Optional[str] = None) -> Dict[str, Any]:
    with _lock():
        doc = _load()
    stamp = _now(now)
    rows = []
    for key, row in sorted(doc["watches"].items()):
        if project_id and key != project_id:
            continue
        due = row.get("status") == "active" and _now(row["next_due"]) <= stamp
        rows.append(dict(row, due=due))
    return {"schema": SCHEMA, "now": stamp.isoformat(timespec="seconds"), "watches": rows}


def run(project_id: str = "", *, now: Optional[str] = None) -> List[Dict[str, Any]]:
    with _lock():
        doc = _load()
        stamp = _now(now)
        results = []
        for key, row in sorted(doc["watches"].items()):
            if project_id and key != project_id:
                continue
            if row.get("status") != "active" or _now(row["next_due"]) > stamp:
                continue
            step = agent.next_step(key)
            project = projects.load_project(key)
            if step.get("stage") == "done" and project.get("mode") == "managed":
                step = dict(step, topic_refresh=research.search_plan(key),
                            topic_refresh_since=row.get("last_run") or row["created_at"])
            row["last_run"] = stamp.isoformat(timespec="seconds")
            row["next_due"] = (stamp + timedelta(hours=float(row["interval_hours"]))).isoformat(
                timespec="seconds")
            row.setdefault("runs", []).append({
                "at": row["last_run"], "stage": step.get("stage"),
                "requires_user_confirmation": step.get("requires_user_confirmation"),
                "topic_refresh_requested": "topic_refresh" in step,
            })
            results.append({"project_id": key, "step": step})
        if results:
            _save(doc)
        return results


def pause(project_id: str, *, paused: bool = True) -> Dict[str, Any]:
    with _lock():
        doc = _load()
        row = doc["watches"].get(project_id)
        if row is None:
            raise ValueError("no watch for %r" % project_id)
        row["status"] = "paused" if paused else "active"
        _save(doc)
        return row
