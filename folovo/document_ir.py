"""Canonical Document IR for approved Folovo drafts.

Compiles an approved Markdown draft once into addressable blocks with verified
evidence citations, links, semantic roles, metrics, tables, media, bibliography
and approval metadata so reading renderers (WeChat, blog, Markdown) and
presentation renderers (HTML deck, editable PPTX) project from the same source
of truth.

``markdown-it-py`` is optional. When it is not installed, a thin standard-library
parser still produces the same block shape, so ``--format html`` and
``--format artifact`` keep working in a core install.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from html import escape
from typing import Any, Dict, List, Tuple
from urllib.parse import urlsplit

COMPILED_DOCUMENT_SCHEMA = "folovo.compiled-document/1"
CITATION_RE = re.compile(r"\[(E\d+)\]")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")

#: Markdown token tag → semantic role. Renderers project by role, never by
#: re-parsing the Markdown themselves.
SEMANTIC_ROLES = {
    "h1": "title",
    "h2": "heading",
    "h3": "subheading",
    "h4": "heading",
    "h5": "heading",
    "h6": "heading",
    "p": "paragraph",
    "blockquote": "quote",
    "ul": "list",
    "ol": "list",
    "li": "list_item",
    "table": "table",
    "thead": "table_head",
    "tbody": "table_body",
    "tr": "table_row",
    "hr": "boundary",
    "code_block": "code",
    "fence": "code",
    "img": "figure",
    "svg": "figure",
    "html_block": "html",
    "html_inline": "html",
}


class _MarkdownUnavailable(Exception):
    """Raised when the optional ``markdown-it-py`` parser is absent."""


@dataclass
class Block:
    key: str
    kind: str
    text: str
    markup: str
    citations: List[str]
    links: List[str]
    role: str = ""

    def __post_init__(self) -> None:
        if not self.role:
            self.role = SEMANTIC_ROLES.get(self.kind, "paragraph")


@dataclass
class CompiledDocument:
    """One approved draft, compiled once and shared by every renderer."""

    schema: str
    project_id: str
    draft_id: str
    platform: str
    title: str
    markdown: str
    content_sha256: str
    review_id: str
    approval: Dict[str, Any]
    source_task_id: str
    blocks: List[Block]
    sources: Dict[str, Dict[str, str]]
    metrics: List[Dict[str, Any]] = field(default_factory=list)
    citations: List[str] = field(default_factory=list)
    links: List[str] = field(default_factory=list)
    tables: List[Dict[str, Any]] = field(default_factory=list)
    media: List[Dict[str, Any]] = field(default_factory=list)

    def manifest(self) -> Dict[str, Any]:
        """Serializable projection recorded in ``editions.json``."""
        return {
            "platform": self.platform,
            "title": self.title,
            "content_sha256": self.content_sha256,
            "review_id": self.review_id,
            "approval": self.approval,
            "source_task_id": self.source_task_id,
            "sources": self.sources,
            "metrics": self.metrics,
            "tables": self.tables,
            "media": self.media,
            "blocks": [
                {
                    "id": block.key,
                    "kind": block.kind,
                    "role": block.role,
                    "text": block.text,
                    "citations": block.citations,
                    "links": block.links,
                }
                for block in self.blocks
            ],
        }


def bytes_digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def is_http_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# markdown-it-py parser (preferred)
# ---------------------------------------------------------------------------

def _inline_text(token: Any) -> str:
    return "".join(
        "\n" if node.type in ("hardbreak", "softbreak") else (node.content or "")
        for node in token.children or []
    )


def _plain_text(tokens: list) -> str:
    """Extract readable plain text, preserving table rows, list items and code blocks."""
    lines: List[str] = []
    cells: List[str] = []
    for pos, token in enumerate(tokens):
        if token.type == "inline":
            text = _inline_text(token)
            if pos and tokens[pos - 1].type in ("td_open", "th_open"):
                cells.append(text)
            else:
                lines.append(text)
        elif token.type == "tr_close":
            lines.append("  ·  ".join(cells))
            cells = []
        elif token.type in ("fence", "code_block"):
            lines.append(token.content)
    return "\n".join(lines).strip()


def _table_rows(group: list) -> List[List[str]]:
    rows: List[List[str]] = []
    current: List[str] = []
    for token in group:
        if token.type == "inline":
            current.append(_inline_text(token))
        elif token.type == "tr_close":
            rows.append(current)
            current = []
    return rows


def _media_items(group: list) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    for token in group:
        for child in token.children or []:
            src = child.attrGet("src")
            if child.type == "image" and src:
                items.append({
                    "alt": "".join(c.content or "" for c in child.children or []),
                    "src": str(src),
                })
    return items


def _parse_groups(markdown: str) -> Tuple[Any, Dict[str, Any], List[list]]:
    try:
        from markdown_it import MarkdownIt
    except ImportError as exc:
        raise _MarkdownUnavailable() from exc
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    env: Dict[str, Any] = {}
    tokens = parser.parse(markdown, env)
    groups: List[list] = []
    start = 0
    for index, token in enumerate(tokens):
        if token.level != 0 or token.nesting == 1:
            continue
        groups.append(tokens[start:index + 1])
        start = index + 1
    return parser, env, groups


def _blocks_from_groups(parser: Any, env: Dict[str, Any], groups: List[list],
                        evidence: Dict[str, Any]) -> Tuple[List[Block], List[Tuple[str, list]],
                                                           List[Tuple[str, List[Dict[str, str]]]]]:
    blocks: List[Block] = []
    table_groups: List[Tuple[str, list]] = []
    media_groups: List[Tuple[str, List[Dict[str, str]]]] = []
    seen: Dict[str, int] = {}
    for group in groups:
        first = group[0]
        kind = first.tag
        info = str(getattr(first, "info", "") or "").strip().lower()
        if first.type == "fence" and info in ("svg", "mermaid"):
            source = str(getattr(first, "content", "") or "")
            if info == "svg":
                from .svg import sanitize_svg
                markup = sanitize_svg(source)
                text = "[SVG 互动图]"
            else:
                from .mermaid import render_mermaid
                from .svg import sanitize_svg
                markup = sanitize_svg(render_mermaid(source))
                text = "[Mermaid 图]"
            fingerprint = bytes_digest(markup.encode("utf-8"))[:16]
            seen[fingerprint] = seen.get(fingerprint, 0) + 1
            key = f"b-{fingerprint}-{seen[fingerprint]}"
            blocks.append(Block(key, "svg", text, markup, [], []))
            continue
        links: List[str] = []
        for item in group:
            for child in item.children or []:
                url = child.attrGet("href") or child.attrGet("src")
                if url:
                    links.append(url)
        text = _plain_text(group)
        if not text and links:
            text = " · ".join(links)
        markup = parser.renderer.render(group, parser.options, env)
        fingerprint = bytes_digest(markup.encode("utf-8"))[:16]
        seen[fingerprint] = seen.get(fingerprint, 0) + 1
        key = f"b-{fingerprint}-{seen[fingerprint]}"
        citations = list(dict.fromkeys(CITATION_RE.findall(text)))
        missing = sorted(set(citations) - evidence.keys())
        if missing:
            raise ValueError("引用缺少来源 " + ", ".join(missing))
        blocks.append(Block(key, kind, text, markup, citations, links))
        if kind == "table":
            table_groups.append((key, group))
        # Images live inside a paragraph in CommonMark; collect them from any
        # group, not only a top-level ``img`` block.
        media = _media_items(group)
        if media:
            media_groups.append((key, media))
    return blocks, table_groups, media_groups


# ---------------------------------------------------------------------------
# Standard-library fallback parser
# ---------------------------------------------------------------------------

def _safe_fallback_url(url: str) -> str:
    raw = str(url or "").strip()
    compact = re.sub(r"[\x00-\x20\x7f]+", "", raw).lower()
    if re.match(r"^(javascript|vbscript|file|data:text/html|data:image/svg)", compact):
        return ""
    if compact.startswith("data:") and not compact.startswith("data:image/"):
        return ""
    # Block credential-bearing URLs like https://user:pass@host
    if re.match(r"^https?://[^/]*@", compact) or compact.startswith("//") and "@" in compact.split("/", 3)[2]:
        return ""
    return raw


def _fallback_inline_html(text: str) -> str:
    """Very small inline renderer: escape first, then safe links/images/code/emphasis."""
    value = escape(text, quote=False)

    def _img(match):
        safe = _safe_fallback_url(match.group(2))
        if not safe:
            return escape(match.group(1))
        return '<img src="%s" alt="%s">' % (escape(safe, quote=True), escape(match.group(1), quote=True))

    def _link(match):
        safe = _safe_fallback_url(match.group(2))
        if not safe:
            return match.group(1)
        return '<a href="%s">%s</a>' % (escape(safe, quote=True), match.group(1))

    value = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)",
        _img,
        value,
    )
    value = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)",
        _link,
        value,
    )
    value = re.sub(r"`([^`]+)`", lambda match: "<code>%s</code>" % match.group(1), value)
    value = re.sub(r"\*\*([^*]+)\*\*", lambda match: "<strong>%s</strong>" % match.group(1), value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", lambda match: "<em>%s</em>" % match.group(1), value)
    value = re.sub(r"~~([^~]+)~~", lambda match: "<del>%s</del>" % match.group(1), value)
    return value


def _fallback_plain(text: str) -> str:
    value = _IMAGE_RE.sub(lambda match: match.group(1), text)
    value = _LINK_RE.sub(lambda match: match.group(1), value)
    value = re.sub(r"[`*_~]+", "", value)
    return value.strip()


def _starts_block(line: str, lines: List[str], index: int) -> bool:
    if not line.strip():
        return True
    if re.match(r"^(#{1,6})\s+", line):
        return True
    if re.match(r"^(```+|~~~+)", line):
        return True
    if re.match(r"^\s*([-*_])\1\1+\s*$", line):
        return True
    if re.match(r"^\s*>", line):
        return True
    if re.match(r"^\s*([-*+]|\d+[.)])\s+", line):
        return True
    if ("|" in line and index + 1 < len(lines)
            and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[index + 1])):
        return True
    return False


def _fallback_groups(markdown: str) -> List[Tuple[str, str]]:
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    groups: List[Tuple[str, str]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        fence = re.match(r"^(```+|~~~+)\s*([A-Za-z0-9_-]*)", line)
        if fence:
            marker = fence.group(1)[0] * 3
            info = (fence.group(2) or "").lower()
            body: List[str] = []
            index += 1
            while index < len(lines) and not lines[index].startswith(marker):
                body.append(lines[index])
                index += 1
            index += 1
            groups.append(("fence", info, "\n".join(body)))
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            groups.append(("h" + str(len(heading.group(1))), heading.group(2).strip()))
            index += 1
            continue
        if re.match(r"^\s*([-*_])\1\1+\s*$", line):
            groups.append(("hr", ""))
            index += 1
            continue
        if re.match(r"^\s*>", line):
            quote: List[str] = []
            while index < len(lines) and re.match(r"^\s*>", lines[index]):
                quote.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            groups.append(("blockquote", "\n".join(quote)))
            continue
        if ("|" in line and index + 1 < len(lines)
                and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[index + 1])):
            table: List[str] = [line]
            index += 1
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                table.append(lines[index])
                index += 1
            groups.append(("table", "\n".join(table)))
            continue
        if re.match(r"^\s*([-*+]|\d+[.)])\s+", line):
            ordered = bool(re.match(r"^\s*\d+[.)]\s+", line))
            items: List[str] = []
            while index < len(lines) and re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[index]):
                items.append(re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", lines[index]))
                index += 1
            groups.append(("ol" if ordered else "ul", "\n".join(items)))
            continue
        paragraph: List[str] = [line]
        index += 1
        while index < len(lines) and not _starts_block(lines[index], lines, index):
            paragraph.append(lines[index])
            index += 1
        groups.append(("p", "\n".join(paragraph)))
    return groups


def _fallback_table_rows(content: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for index, line in enumerate(content.splitlines()):
        if index == 1 and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


def _fallback_blocks(markdown: str, evidence: Dict[str, Any]) -> Tuple[
        List[Block], List[Tuple[str, List[List[str]]]], List[Tuple[str, List[Dict[str, str]]]]]:
    blocks: List[Block] = []
    tables: List[Tuple[str, List[List[str]]]] = []
    media: List[Tuple[str, List[Dict[str, str]]]] = []
    seen: Dict[str, int] = {}
    for item in _fallback_groups(markdown):
        kind = item[0]
        info = item[1] if kind == "fence" else ""
        content = item[-1]
        if kind == "fence" and info in ("svg", "mermaid"):
            if info == "svg":
                from .svg import sanitize_svg
                markup = sanitize_svg(content)
                text = "[SVG 互动图]"
            else:
                from .mermaid import render_mermaid
                from .svg import sanitize_svg
                markup = sanitize_svg(render_mermaid(content))
                text = "[Mermaid 图]"
            fingerprint = bytes_digest(markup.encode("utf-8"))[:16]
            seen[fingerprint] = seen.get(fingerprint, 0) + 1
            key = f"b-{fingerprint}-{seen[fingerprint]}"
            blocks.append(Block(key, "svg", text, markup, [], []))
            continue
        if kind == "hr":
            text = ""
            markup = "<hr>"
        elif kind in ("code_block", "fence"):
            text = content
            markup = "<pre><code>%s</code></pre>" % escape(content)
        elif kind in ("ul", "ol"):
            items = [item for item in content.split("\n") if item.strip()]
            text = "\n".join(_fallback_plain(item) for item in items)
            markup = "<%s>%s</%s>" % (
                kind, "".join("<li>%s</li>" % _fallback_inline_html(item) for item in items), kind)
        elif kind == "blockquote":
            text = _fallback_plain(content)
            markup = "<blockquote><p>%s</p></blockquote>" % _fallback_inline_html(content)
        elif kind == "table":
            rows = _fallback_table_rows(content)
            text = "\n".join("  ·  ".join(cell for cell in row if cell) for row in rows)
            rendered = []
            for row_index, row in enumerate(rows):
                tag = "th" if row_index == 0 else "td"
                rendered.append("<tr>%s</tr>" % "".join(
                    "<%s>%s</%s>" % (tag, _fallback_inline_html(cell), tag) for cell in row))
            markup = "<table><thead>%s</thead><tbody>%s</tbody></table>" % (
                rendered[0] if rendered else "", "".join(rendered[1:]))
        else:
            text = _fallback_plain(content)
            tag = kind if kind.startswith("h") else "p"
            markup = "<%s>%s</%s>" % (tag, _fallback_inline_html(content), tag)
        links: List[str] = []
        for match in _LINK_RE.finditer(content):
            links.append(match.group(2))
        for match in _IMAGE_RE.finditer(content):
            links.append(match.group(2))
        citations = list(dict.fromkeys(CITATION_RE.findall(text)))
        missing = sorted(set(citations) - evidence.keys())
        if missing:
            raise ValueError("引用缺少来源 " + ", ".join(missing))
        fingerprint = bytes_digest(markup.encode("utf-8"))[:16]
        seen[fingerprint] = seen.get(fingerprint, 0) + 1
        key = f"b-{fingerprint}-{seen[fingerprint]}"
        blocks.append(Block(key, kind, text, markup, citations, links))
        if kind == "table":
            tables.append((key, _fallback_table_rows(content)))
        items = [
            {"alt": match.group(1), "src": match.group(2)}
            for match in _IMAGE_RE.finditer(content)
        ]
        if items:
            media.append((key, items))
    return blocks, tables, media


# ---------------------------------------------------------------------------
# Public compile API
# ---------------------------------------------------------------------------

def compile_blocks(markdown: str, evidence: Dict[str, Any]) -> List[Block]:
    try:
        parser, env, groups = _parse_groups(markdown)
    except _MarkdownUnavailable:
        blocks, _, _ = _fallback_blocks(markdown, evidence)
    else:
        blocks, _, _ = _blocks_from_groups(parser, env, groups, evidence)
    if not any(block.text for block in blocks):
        raise ValueError("批准稿缺少可展示正文")
    return blocks


def extract_sources(blocks: List[Block], evidence: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """Coalesce an exact generated bibliography, preserving any author additions."""
    ids = dict.fromkeys(eid for block in blocks for eid in block.citations)
    heading_labels = ("参考来源", "参考来源：", "证据附录", "证据附录：")
    if (len(blocks) > 2 and blocks[-2].text.strip() in heading_labels
            and blocks[-1].kind == "ul"):
        expected: Dict[str, str] = {}
        for eid, row in evidence.items():
            title = row.get("title") or row.get("statement") or eid
            url = row.get("url") or ""
            suffix = f"：{url}" if url else ""
            expected[f"{eid} {title}{suffix}"] = eid
            expected[f"{eid} {row.get('title') or ''}：{url}"] = eid
        lines = [line.strip() for line in blocks[-1].text.splitlines() if line.strip()]
        if lines and all(line in expected for line in lines):
            ids.update(dict.fromkeys(expected[line] for line in lines))
            del blocks[-2:]
            if blocks and blocks[-1].kind == "hr":
                del blocks[-1]
    return {
        eid: {
            "title": str(evidence[eid].get("title") or ""),
            "url": str(evidence[eid].get("url") or ""),
        }
        for eid in ids
    }


def approval_snapshot(draft: Dict[str, Any], review_record: Dict[str, Any]) -> Dict[str, Any]:
    approval = draft.get("approved_review") or {}
    result: Dict[str, Any] = {
        "actor": str(approval.get("actor") or ""),
        "actor_role": str(approval.get("actor_role") or ""),
        "approved_at": str(approval.get("approved_at") or approval.get("at") or ""),
        "review_verdict": str(approval.get("review_verdict") or review_record.get("verdict") or ""),
        "content_sha256": str(approval.get("content_sha256") or ""),
        "review_id": str(approval.get("review_id") or review_record.get("id") or ""),
        "channel": str(approval.get("channel") or ""),
    }
    if approval.get("note"):
        result["note"] = str(approval["note"])
    if approval.get("exception_reason"):
        result["exception_reason"] = str(approval["exception_reason"])
    return result


def _metrics(evidence: Dict[str, Any]) -> List[Dict[str, Any]]:
    metrics: List[Dict[str, Any]] = []
    for eid, row in evidence.items():
        value = row.get("value")
        if value in (None, ""):
            continue
        metrics.append({
            "evidence_id": eid,
            "value": str(value),
            "unit": str(row.get("unit") or ""),
            "metric": str(row.get("metric") or row.get("title") or ""),
            "scope": str(row.get("scope") or row.get("entity") or ""),
            "source": str(row.get("source") or ""),
        })
    return metrics


def compile_document(project_id: str, draft: Dict[str, Any], evidence: Dict[str, Any],
                     title: str, review_record: Dict[str, Any],
                     source_task_id: str = "") -> CompiledDocument:
    """Compile one approved draft into the shared IR used by every renderer."""
    markdown = str(draft.get("markdown") or "")
    try:
        parser, env, groups = _parse_groups(markdown)
    except _MarkdownUnavailable:
        blocks, table_pairs, media_pairs = _fallback_blocks(markdown, evidence)
    else:
        blocks, table_groups, media_groups = _blocks_from_groups(parser, env, groups, evidence)
        table_pairs = [(key, _table_rows(group)) for key, group in table_groups]
        media_pairs = media_groups
    if not any(block.text for block in blocks):
        raise ValueError("批准稿缺少可展示正文")
    sources = extract_sources(blocks, evidence)
    by_key = {block.key: block for block in blocks}
    tables = [{"block_id": key, "rows": rows, "text": by_key[key].text}
              for key, rows in table_pairs if key in by_key]
    media = [{"block_id": key, **item}
             for key, items in media_pairs for item in items]
    citations = list(dict.fromkeys(eid for block in blocks for eid in block.citations))
    links = list(dict.fromkeys(link for block in blocks for link in block.links))
    approval = approval_snapshot(draft, review_record)
    return CompiledDocument(
        schema=COMPILED_DOCUMENT_SCHEMA,
        project_id=project_id,
        draft_id=str(draft.get("id") or "D1"),
        platform=str(draft.get("platform") or ""),
        title=title,
        markdown=markdown,
        content_sha256=str((draft.get("approved_review") or {}).get("content_sha256")
                           or review_record.get("content_sha256") or ""),
        review_id=str(approval.get("review_id") or ""),
        approval=approval,
        source_task_id=source_task_id,
        blocks=blocks,
        sources=sources,
        metrics=_metrics(evidence),
        citations=citations,
        links=links,
        tables=tables,
        media=media,
    )
