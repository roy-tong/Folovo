"""Markdown projection: the approved draft plus the full evidence appendix."""
from __future__ import annotations

from typing import Any, Dict

from ..document_ir import CompiledDocument


def render_markdown(document: CompiledDocument, evidence: Dict[str, Any]) -> str:
    lines = [document.markdown.rstrip(), "", "---", "", "## 证据附录", ""]
    for eid, row in sorted(evidence.items(), key=lambda pair: int(pair[0][1:])):
        lines.append(f"- {eid} {row.get('title') or ''}：{row.get('url') or ''}")
    return "\n".join(lines).strip() + "\n"
