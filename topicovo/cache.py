from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

from .http import Response, fetch


def cache_root() -> Path:
    root = os.environ.get("TOPICOVO_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".topicovo"
    path = base / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _paths(url: str):
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    root = cache_root()
    return root / f"{key}.json", root / f"{key}.body"


def fetch_cached(
    url: str,
    ttl_seconds: int = 1800,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 20,
) -> Response:
    meta_path, body_path = _paths(url)
    meta: Dict[str, object] = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}

    age = time.time() - float(meta.get("fetched_at", 0) or 0)
    if body_path.exists() and age < ttl_seconds:
        try:
            return Response(
                status=200,
                headers=dict(meta.get("headers", {})),
                body=body_path.read_bytes(),
                url=url,
            )
        except OSError:
            pass

    request_headers = dict(headers or {})
    etag = str(meta.get("etag", "") or "")
    if etag:
        request_headers["If-None-Match"] = etag

    resp = fetch(url, headers=request_headers, timeout=timeout)
    if resp.status == 304 and body_path.exists():
        try:
            meta["fetched_at"] = time.time()
            meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            return Response(
                status=200,
                headers=dict(meta.get("headers", {})),
                body=body_path.read_bytes(),
                url=url,
            )
        except OSError:
            pass

    if resp.status == 200 and resp.body:
        try:
            body_path.write_bytes(resp.body)
            meta = {
                "url": url,
                "fetched_at": time.time(),
                "etag": resp.headers.get("etag", ""),
                "headers": resp.headers,
            }
            meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return resp

    if resp.status >= 400 and body_path.exists():
        try:
            cached = body_path.read_bytes()
            cached_headers = dict(meta.get("headers", {}))
            cached_headers["x-topicovo-stale"] = "1"
            return Response(
                status=200,
                headers=cached_headers,
                body=cached,
                url=url,
                stale=True,
                error=resp.error,
            )
        except OSError:
            pass
    return resp
