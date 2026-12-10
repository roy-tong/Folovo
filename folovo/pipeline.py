from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import SCHEMA_VERSION, __version__
from . import store
from .dedup import dedupe
from .feeds import profile_feeds
from . import telemetry as _telemetry
from .normalize import iso, now_utc
from .rank import rank_items
from .render import render_brief
from .sources import FEEDS, SOURCE_REGISTRY, fetch_all, resolve_sources


def parse_terms(query: str) -> List[str]:
    parts = re.split(r"[,，、;；|]+", query or "")
    terms: List[str] = []
    for part in parts:
        text = part.strip()
        if text and text not in terms:
            terms.append(text)
    if not terms and (query or "").strip():
        terms = [query.strip()]
    return terms


def slugify(query: str) -> str:
    text = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", query or "").strip("-")
    return (text[:32] or "sweep").lower()


def _source_counts(items: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for item in items:
        source_id = str((item.get("source") or {}).get("id", ""))
        key = source_id.split(":", 1)[0] if source_id else "unknown"
        counts[key] = counts.get(key, 0) + 1
    return counts


def _bucket(value: int) -> str:
    if value <= 0:
        return "0"
    if value < 10:
        return "1-9"
    if value < 100:
        return "10-99"
    if value < 1000:
        return "100-999"
    return "1000+"


def run_sweep(
    query: str,
    days: int = 7,
    limit: int = 60,
    sources: str = "auto",
    en_query: Optional[str] = None,
    feeds: Optional[Sequence[str]] = None,
    half_life: float = 7.0,
    per_source: Optional[int] = None,
    profiles: Optional[Sequence[str]] = None,
    db_path: Optional[str] = None,
    write_db: bool = True,
    out: str = "./runs",
) -> Dict[str, Any]:
    terms = parse_terms(query)
    if not terms:
        raise ValueError("query 不能为空")
    selected = resolve_sources(sources, days)
    if not selected:
        raise ValueError(f"没有可用的信源：{sources}")

    started = now_utc()
    feed_items: List[Any] = list(feeds or [])
    if profiles:
        feed_items.extend(profile_feeds(profiles))
    raw_results = fetch_all(
        terms=terms,
        days=days,
        limit=limit,
        sources=selected,
        en_query=en_query,
        feeds=feed_items or None,
        per_source=per_source,
    )

    raw_items: List[Dict[str, Any]] = []
    source_rows: List[Dict[str, Any]] = []
    for result in raw_results:
        raw_items.extend(result.items)
        registry = SOURCE_REGISTRY.get(result.source_id, {})
        source_rows.append(
            {
                "source_id": result.source_id,
                "name": registry.get("name", result.source_id),
                "count": len(result.items),
                "elapsed_ms": result.elapsed_ms,
                "requests": result.requests,
                "warnings": result.warnings,
                "error": result.error,
            }
        )

    raw_count = len(raw_items)
    unique = dedupe(raw_items)
    ranked = rank_items(unique, terms, half_life)
    items = ranked[: max(1, limit)]

    generated_at = iso(now_utc()) or ""
    params = {
        "query": query,
        "terms": terms,
        "days": days,
        "limit": limit,
        "sources": selected,
        "en_query": en_query,
        "feeds": [
            (item.get("url") if isinstance(item, dict) else str(item))
            for item in feed_items
        ],
        "profiles": list(profiles or []),
        "half_life": half_life,
        "per_source": per_source,
    }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": __version__,
        "generated_at": generated_at,
        "params": params,
        "counts": {
            "raw": raw_count,
            "deduped": len(unique),
            "returned": len(items),
            "zh": sum(1 for item in items if item.get("lang") == "zh"),
            "clusters": sum(1 for item in items if int(item.get("duplicate_count", 1)) > 1),
            "by_source": _source_counts(items),
        },
        "sources": source_rows,
        "elapsed_ms": int((now_utc() - started).total_seconds() * 1000),
        "db": {
            "enabled": bool(write_db),
            "path": str(Path(db_path).expanduser()) if db_path else (str(store.default_db_path()) if write_db else None),
            "recorded": False,
        },
    }

    run_id = f"{started.astimezone().strftime('%Y%m%d-%H%M%S')}-{slugify(query)}-{uuid.uuid4().hex[:4]}"
    run_dir = Path(out).expanduser() / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    with (run_dir / "items.jsonl").open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    brief = render_brief(
        query=query,
        terms=terms,
        items=items,
        source_results=source_rows,
        params=params,
        generated_at=generated_at,
    )
    (run_dir / "brief.md").write_text(brief, encoding="utf-8")
    if write_db:
        try:
            db_info = store.record_run(
                db_path=db_path,
                run_id=run_dir.name,
                query=query,
                params=params,
                items=items,
                run_dir=str(run_dir),
                counts=manifest["counts"],
            )
            db_info["enabled"] = True
            db_info["recorded"] = True
            manifest["db"] = db_info
        except Exception as exc:  # noqa: BLE001 - persistence must not kill a sweep
            manifest["db"] = {
                "enabled": True,
                "path": str(Path(db_path).expanduser()) if db_path else str(store.default_db_path()),
                "recorded": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    (run_dir / "run.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "run_dir": str(run_dir),
        "brief": brief,
        "items": items,
        "manifest": manifest,
    }


def load_run(run_dir: str) -> Dict[str, Any]:
    path = Path(run_dir).expanduser()
    manifest_path = path / "run.json"
    brief_path = path / "brief.md"
    items_path = path / "items.jsonl"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    brief = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
    items = []
    if items_path.exists():
        for line in items_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                items.append(json.loads(line))
    _telemetry.emit(
        "capability.completed", status="completed",
        product_event="content.source.discovered",
        details={"phase": "discovery", "stage_id": "sweep",
                 "source_count": len(selected), "record_count": len(items),
                 "record_count_bucket": _bucket(len(items))})
    return {"run_dir": str(path), "manifest": manifest, "brief": brief, "items": items}


def latest_run(base: str = "./runs") -> Optional[str]:
    root = Path(base).expanduser()
    if not root.exists():
        return None
    candidates = [path for path in root.iterdir() if path.is_dir() and (path / "run.json").exists()]
    if not candidates:
        return None
    return str(max(candidates, key=lambda path: path.stat().st_mtime))
