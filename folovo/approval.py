"""Signed human-approval confirmations for content drafts.

The CLI issues a short-lived confirmation token only after an interactive
terminal confirmation. The approval API accepts that token, never a bare actor
string. The token binds the project, draft, review, content hash and exception
to the named person; it is a procedural credential, not identity verification.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

SCHEMA = "folovo.approval-confirmation/1"
TOKEN_TTL_SECONDS = 600


def _secret_path() -> Path:
    override = os.environ.get("FOLOVO_APPROVAL_SECRET")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".folovo" / "approval-secret"


def _secret() -> bytes:
    path = _secret_path()
    if path.is_file():
        data = path.read_bytes()
        if data.endswith(b"\n"):
            data = data[:-1]
        if data.endswith(b"\r"):
            data = data[:-1]
        if len(data) >= 32:
            return data
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    data = secrets.token_bytes(32)
    path.write_bytes(data + b"\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return data


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _canonical(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _sign(payload: Dict[str, Any]) -> str:
    body = _b64(_canonical(payload))
    signature = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return body + "." + signature


def issue_confirmation(project_id: str, draft_id: str, review: Dict[str, Any],
                       actor: str, *, allow_unchecked: bool = False,
                       exception_reason: str = "", channel: str = "cli",
                       issued_at: Optional[str] = None) -> str:
    actor = str(actor or "").strip()
    if not actor:
        raise ValueError("approval confirmation requires a named actor")
    if channel not in ("cli", "host"):
        raise ValueError("approval confirmation channel must be cli or host")
    issued_at = issued_at or datetime.now(timezone.utc).isoformat()
    payload = {
        "schema": SCHEMA, "project_id": project_id, "draft_id": draft_id,
        "review_id": review.get("id"), "content_sha256": review.get("content_sha256"),
        "review_verdict": review.get("verdict"), "actor": actor,
        "issued_at": issued_at, "channel": channel,
        "allow_unchecked": bool(allow_unchecked),
        "exception_reason": str(exception_reason or "").strip(),
        "nonce": secrets.token_hex(12),
    }
    return _sign(payload)


def verify_confirmation(token: str, project_id: str, draft_id: str,
                        review: Dict[str, Any], *, actor: Optional[str] = None,
                        now: Optional[datetime] = None) -> Dict[str, Any]:
    try:
        body, signature = str(token or "").rsplit(".", 1)
        expected = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("approval confirmation signature is invalid")
        payload = json.loads(_unb64(body))
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        if isinstance(exc, ValueError) and "signature is invalid" in str(exc):
            raise
        raise ValueError("approval confirmation token is invalid") from exc
    if payload.get("schema") != SCHEMA:
        raise ValueError("approval confirmation schema is invalid")
    if (payload.get("project_id") != project_id
            or payload.get("draft_id") != draft_id
            or payload.get("review_id") != review.get("id")
            or payload.get("content_sha256") != review.get("content_sha256")
            or payload.get("review_verdict") != review.get("verdict")):
        raise ValueError("approval confirmation does not match the current review")
    if actor is not None and str(actor).strip() != payload.get("actor"):
        raise ValueError("approval confirmation actor does not match")
    issued = datetime.fromisoformat(str(payload.get("issued_at")).replace("Z", "+00:00"))
    current = now or datetime.now(timezone.utc)
    if issued.tzinfo is None:
        raise ValueError("approval confirmation timestamp must include a timezone")
    age = (current - issued).total_seconds()
    if age < -60 or age > TOKEN_TTL_SECONDS:
        raise ValueError("approval confirmation has expired; run approve again")
    return payload


__all__ = ["SCHEMA", "TOKEN_TTL_SECONDS", "issue_confirmation", "verify_confirmation"]
