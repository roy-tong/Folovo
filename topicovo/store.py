from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from .normalize import iso, now_utc

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  query TEXT NOT NULL,
  terms TEXT NOT NULL,
  days INTEGER NOT NULL,
  sources TEXT NOT NULL,
  created_at TEXT NOT NULL,
  run_dir TEXT,
  counts TEXT,
  params TEXT
);
CREATE TABLE IF NOT EXISTS items (
  key TEXT PRIMARY KEY,
  item_id TEXT NOT NULL,
  source_id TEXT,
  source_name TEXT,
  title TEXT,
  summary TEXT,
  url TEXT,
  url_page TEXT,
  published_at TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  seen_count INTEGER NOT NULL DEFAULT 1,
  last_rank_score REAL,
  last_query TEXT,
  lang TEXT,
  category TEXT,
  native TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_source ON items(source_id);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at);
CREATE INDEX IF NOT EXISTS idx_items_last_seen ON items(last_seen_at);
CREATE TABLE IF NOT EXISTS item_runs (
  run_id TEXT NOT NULL,
  item_key TEXT NOT NULL,
  query TEXT NOT NULL,
  rank_score REAL,
  matched_terms TEXT,
  seen_at TEXT NOT NULL,
  PRIMARY KEY (run_id, item_key)
);
CREATE INDEX IF NOT EXISTS idx_item_runs_query ON item_runs(query, seen_at);
"""


def default_db_path() -> Path:
    root = os.environ.get("TOPICOVO_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".topicovo"
    base.mkdir(parents=True, exist_ok=True)
    return base / "topicovo.db"


def connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = Path(db_path).expanduser() if db_path else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def item_key(item: Dict[str, Any]) -> str:
    basis = item.get("url") or item.get("url_page") or item.get("id") or item.get("title")
    return hashlib.sha1(str(basis).encode("utf-8")).hexdigest()[:24]


UPSERT_ITEM = """
INSERT INTO items (
  key, item_id, source_id, source_name, title, summary, url, url_page,
  published_at, first_seen_at, last_seen_at, seen_count, last_rank_score,
  last_query, lang, category, native
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
ON CONFLICT(key) DO UPDATE SET
  item_id = excluded.item_id,
  source_id = excluded.source_id,
  source_name = excluded.source_name,
  title = excluded.title,
  summary = excluded.summary,
  url = excluded.url,
  url_page = excluded.url_page,
  published_at = excluded.published_at,
  last_seen_at = excluded.last_seen_at,
  seen_count = items.seen_count + 1,
  last_rank_score = excluded.last_rank_score,
  last_query = excluded.last_query,
  lang = excluded.lang,
  category = excluded.category,
  native = excluded.native
"""


def record_run(
    db_path: Optional[str],
    run_id: str,
    query: str,
    params: Dict[str, Any],
    items: List[Dict[str, Any]],
    run_dir: str,
    counts: Dict[str, Any],
) -> Dict[str, Any]:
    path = Path(db_path).expanduser() if db_path else default_db_path()
    conn = connect(str(path))
    try:
        seen_at = iso(now_utc()) or ""
        conn.execute(
            "INSERT OR REPLACE INTO runs "
            "(run_id, query, terms, days, sources, created_at, run_dir, counts, params) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                query,
                json.dumps(params.get("terms", []), ensure_ascii=False),
                int(params.get("days", 7) or 7),
                json.dumps(params.get("sources", []), ensure_ascii=False),
                seen_at,
                run_dir,
                json.dumps(counts, ensure_ascii=False),
                json.dumps(params, ensure_ascii=False),
            ),
        )
        for item in items:
            key = item_key(item)
            source = item.get("source") or {}
            conn.execute(
                UPSERT_ITEM,
                (
                    key,
                    item.get("id", ""),
                    source.get("id", ""),
                    source.get("name", ""),
                    item.get("title", ""),
                    item.get("summary", ""),
                    item.get("url", ""),
                    item.get("url_page", ""),
                    item.get("published_at"),
                    seen_at,
                    seen_at,
                    item.get("rank_score", 0),
                    query,
                    item.get("lang", ""),
                    item.get("category", ""),
                    json.dumps(item.get("native") or {}, ensure_ascii=False),
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO item_runs "
                "(run_id, item_key, query, rank_score, matched_terms, seen_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    key,
                    query,
                    item.get("rank_score", 0),
                    json.dumps((item.get("query") or {}).get("matched_terms", []), ensure_ascii=False),
                    seen_at,
                ),
            )
        conn.commit()
        return {"path": str(path), "run_id": run_id, "items": len(items)}
    finally:
        conn.close()


def history(
    db_path: Optional[str] = None,
    query: Optional[str] = None,
    days: int = 30,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    conn = connect(db_path)
    try:
        where = []
        args: List[Any] = []
        if query:
            where.append("r.query = ?")
            args.append(query)
        if days > 0:
            cutoff = iso(now_utc() - timedelta(days=days)) or ""
            where.append("r.created_at >= ?")
            args.append(cutoff)
        where_sql = "WHERE " + " AND ".join(where) if where else ""
        args.append(max(1, limit))
        rows = conn.execute(
            f"""
            SELECT r.run_id, r.query, r.created_at, r.days, r.sources, r.run_dir,
                   COUNT(ir.item_key) AS item_count
            FROM runs r
            LEFT JOIN item_runs ir ON ir.run_id = r.run_id
            {where_sql}
            GROUP BY r.run_id
            ORDER BY r.created_at DESC
            LIMIT ?
            """,
            args,
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["sources"] = json.loads(item.get("sources") or "[]")
            except json.JSONDecodeError:
                pass
            result.append(item)
        return result
    finally:
        conn.close()


def trend(
    query: str,
    db_path: Optional[str] = None,
    days: int = 30,
) -> List[Dict[str, Any]]:
    conn = connect(db_path)
    try:
        cutoff = iso(now_utc() - timedelta(days=max(1, days))) or ""
        seen_rows = conn.execute(
            """
            SELECT substr(ir.seen_at, 1, 10) AS day,
                   COUNT(DISTINCT ir.item_key) AS seen
            FROM item_runs ir
            JOIN runs r ON r.run_id = ir.run_id
            WHERE r.query = ? AND ir.seen_at >= ?
            GROUP BY day
            ORDER BY day
            """,
            (query, cutoff),
        ).fetchall()
        new_rows = conn.execute(
            """
            SELECT substr(first_seen, 1, 10) AS day, COUNT(*) AS new_items
            FROM (
              SELECT ir.item_key, MIN(ir.seen_at) AS first_seen
              FROM item_runs ir
              JOIN runs r ON r.run_id = ir.run_id
              WHERE r.query = ?
              GROUP BY ir.item_key
            )
            WHERE first_seen >= ?
            GROUP BY day
            ORDER BY day
            """,
            (query, cutoff),
        ).fetchall()
        new_map = {row["day"]: row["new_items"] for row in new_rows}
        return [
            {
                "day": row["day"],
                "seen": row["seen"],
                "new": int(new_map.get(row["day"], 0)),
            }
            for row in seen_rows
        ]
    finally:
        conn.close()


def export_items(
    db_path: Optional[str] = None,
    query: Optional[str] = None,
    since: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = connect(db_path)
    try:
        where = []
        args: List[Any] = []
        if query:
            where.append(
                "i.key IN (SELECT DISTINCT ir.item_key FROM item_runs ir "
                "JOIN runs r ON r.run_id = ir.run_id WHERE r.query = ?)"
            )
            args.append(query)
        if since:
            where.append("i.last_seen_at >= ?")
            args.append(since)
        where_sql = "WHERE " + " AND ".join(where) if where else ""
        rows = conn.execute(
            f"SELECT i.* FROM items i {where_sql} ORDER BY i.published_at DESC",
            args,
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["native"] = json.loads(item.get("native") or "{}")
            except json.JSONDecodeError:
                item["native"] = {}
            result.append(item)
        return result
    finally:
        conn.close()


def stats(db_path: Optional[str] = None) -> Dict[str, int]:
    conn = connect(db_path)
    try:
        runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        links = conn.execute("SELECT COUNT(*) FROM item_runs").fetchone()[0]
        return {"runs": int(runs), "items": int(items), "item_runs": int(links)}
    finally:
        conn.close()
