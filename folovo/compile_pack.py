"""Single-call content compilation & domain-whitelist check (`folovo compile-pack`).

Enforces ``allowed_domains`` on BOTH explicit source URLs AND URLs embedded
inside ``draft_text`` so unapproved links never slip past formal delivery.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence
from urllib.parse import urlparse

from . import routing

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)


def _domain_allowed(url: str, allowed: set[str]) -> bool:
    if not allowed:
        return True
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    return any(host == d or host.endswith("." + d) for d in allowed)


def compile_pack(
    *,
    prompt: str,
    draft_text: str = "",
    sources: Sequence[Mapping[str, Any]] = (),
    allowed_domains: Iterable[str] = (),
) -> Dict[str, Any]:
    decision = routing.classify(prompt)
    allowed = {str(d).strip().lower().lstrip(".") for d in allowed_domains if str(d).strip()}
    accepted_sources: List[Dict[str, Any]] = []
    rejected_sources: List[Dict[str, str]] = []
    rejected_body_urls: List[Dict[str, str]] = []

    for src in sources:
        url = str(src.get("url") or "").strip()
        if url and not _domain_allowed(url, allowed):
            rejected_sources.append({"url": url, "reason": "domain_not_in_allowed_domains"})
            continue
        accepted_sources.append(dict(src))

    for match in URL_RE.findall(str(draft_text or "")):
        url = match.rstrip(".,;:!?，。；：！？")
        if allowed and not _domain_allowed(url, allowed):
            rejected_body_urls.append({"url": url, "reason": "body_url_not_in_allowed_domains"})

    warnings: List[str] = []
    errors: List[str] = []
    if decision["intent"] == "polish" and not draft_text.strip():
        warnings.append("polish_intent_missing_source_text")
    if rejected_sources:
        errors.append(f"{len(rejected_sources)}_source_url_rejected_by_domain_whitelist")
    if rejected_body_urls:
        errors.append(f"{len(rejected_body_urls)}_draft_body_url_rejected_by_domain_whitelist")

    status = "FAIL" if errors else ("PASS_WITH_GAP" if warnings else "PASS")
    return {
        "mode": "compile_pack_preview",
        "intent": decision["intent"],
        "confidence": decision["confidence"],
        "decision": decision,
        "accepted_sources": accepted_sources,
        "rejected_sources": rejected_sources,
        "rejected_body_urls": rejected_body_urls,
        "errors": errors,
        "warnings": warnings,
        "formal_ready": not errors and not warnings,
        "status": status,
        "boundary": "Deterministic intent routing and source+body URL whitelist check; does not fetch URLs or publish content.",
    }
