"""One 1600 x 900 page plan for HTML slides and editable PowerPoint text.

The plan is projected from the canonical document IR; it never re-parses the
Markdown and never changes a fact. HTML and PPTX share the same boxes, so a
page label, block id and citation stay identical across every medium.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .. import design, knowledge
from ..document_ir import Block, CompiledDocument, is_http_url

DEFAULT_PPTX_FONT = "PingFang SC"


def _deck_module():
    # The facade re-exports the shared reviewer and renderer; importing it
    # lazily keeps ``folovo.deck`` free to import this module.
    from .. import deck

    return deck


def _render_builtin_slides(title: str, theme: str, colors: Dict[str, str],
                           slides: List[Dict[str, Any]], stage: Path) -> Optional[Dict[str, Any]]:
    renderer = knowledge._load("slide_renderer")
    if renderer is None:
        return None
    return renderer.render_html_deck(
        title, slides, theme=theme, colors=colors, out_path=stage / "deck.html"
    )


@dataclass
class Box:
    key: str
    text: str
    x: int
    y: int
    width: int
    size: int
    line: int
    color: str
    bold: bool = False
    url: str = ""
    height: int = 0

    def __post_init__(self) -> None:
        if self.height <= 0:
            self.height = self.line * max(1, len(self.text.splitlines()))


def _wrap(text: str, limit: int) -> List[str]:
    """Estimate wrapped display lines for vertical pagination without double-wrapping."""
    lines: List[str] = []
    for paragraph in text.splitlines():
        line = ""
        units = 0.0
        for word in re.findall(r"\[E\d+\]|[a-zA-Z0-9_.%+-]{1,18}|.", paragraph.expandtabs(4)):
            width = sum(2.0 if unicodedata.east_asian_width(c) in "WF" else 1.25 for c in word)
            if line and units + width > limit and word not in "，。；、！？：）”》」,.!?":
                lines.append(line.rstrip())
                line, units = "", 0.0
            line += word
            units += width
        if line.strip():
            lines.append(line.rstrip())
    if len(text.splitlines()) == 1 and len(lines) > 1 and len(lines[-1]) < 5 and len(lines[-2]) >= 10:
        previous = lines[-2]
        split = len(previous) * 2 // 3
        if (unicodedata.east_asian_width(previous[split]) == "W"
                and previous[split] not in "，。；、！？：）”》」"):
            lines[-2], lines[-1] = previous[:split], previous[split:] + lines[-1]
    return lines or [""]


def _join_wrapped_slice(lines: List[str], had_explicit_breaks: bool) -> str:
    """Reconstruct natural paragraph text from a wrapped slice without synthetic hard newlines."""
    if had_explicit_breaks:
        return "\n".join(lines)
    joined = ""
    for part in lines:
        if not joined:
            joined = part
        elif joined[-1].isascii() and joined[-1].isalnum() and part and part[0].isascii() and part[0].isalnum():
            joined += " " + part
        else:
            joined += part
    return joined


def plan_pages(title: str, blocks: List[Block], sources: Dict[str, Dict[str, str]]) -> List[List[Box]]:
    """Preserve all body blocks across 1600x900 slides using single-pass line estimation."""
    pages: List[List[Box]] = []
    first = blocks[0]
    cover_key = first.key if first.kind == "h1" else "title"
    title_lines = _wrap(title, 32)
    title_has_breaks = "\n" in title
    for offset in range(0, len(title_lines), 5):
        slice_lines = title_lines[offset:offset + 5]
        chunk_text = title if (offset == 0 and len(title_lines) <= 5) else _join_wrapped_slice(slice_lines, title_has_breaks)
        height = 94 * len(slice_lines)
        pages.append([
            Box(cover_key, chunk_text, 100, 425 - 47 * len(slice_lines),
                1400, 74, 94, "ink", bold=True, height=height)
        ])

    heading: Optional[Block] = None
    # Each body entry holds (block, raw_text, compact_line_count).
    body: List[Tuple[Block, str, int]] = []
    remaining = 10

    def flush() -> None:
        nonlocal body, remaining
        if not body and not heading:
            return
        page: List[Box] = []
        if heading:
            heading_lines = _wrap(heading.text, 50)
            page.append(Box(
                heading.key, heading.text, 100, 78, 1400, 48, 64, "accent",
                bold=True, height=64 * len(heading_lines),
            ))
        spacious_counts = [len(_wrap(raw_text, 60)) for _, raw_text, _ in body]
        spacious = sum(count * 60 + 22 for count in spacious_counts) <= 510
        size, line_height, gap = (40, 60, 22) if spacious else (33, 48, 16)
        counts = spacious_counts if spacious else [count for _, _, count in body]
        total_height = sum(count * line_height + gap for count in counts)
        y = (250 + (520 - total_height) // 3) if heading else (860 - total_height) // 2
        for (block, raw_text, _), line_count in zip(body, counts):
            box_height = line_count * line_height
            page.append(Box(
                block.key, raw_text, 100, y, 1400, size, line_height,
                "accent" if block.kind == "blockquote" else "ink",
                height=box_height,
            ))
            y += box_height + gap
        pages.append(page)
        body = []
        remaining = 10

    for block in blocks:
        if block.key == cover_key or not block.text:
            continue
        if block.kind in ("h1", "h2", "h3"):
            if block.kind == "h3" and heading is not None and not body:
                # Keep h2 + immediate h3 together instead of emitting an empty heading-only slide.
                pass
            else:
                flush()
                heading = None
                if len(_wrap(block.text, 50)) <= 2:
                    heading = block
                    continue
        compact_lines = _wrap(block.text, 73)
        if len(compact_lines) <= remaining:
            # Whole block fits on current page: preserve original unwrapped text.
            body.append((block, block.text, len(compact_lines)))
            remaining -= len(compact_lines) + 1
            continue
        has_breaks = "\n" in block.text
        cursor = compact_lines
        while cursor:
            if remaining < 2:
                flush()
            count = min(remaining, len(cursor))
            if count == len(cursor) and cursor is compact_lines:
                chunk_text = block.text
            else:
                chunk_text = _join_wrapped_slice(cursor[:count], has_breaks)
            body.append((block, chunk_text, count))
            remaining -= count + 1
            cursor = cursor[count:]
            if cursor:
                flush()
    flush()

    if sources:
        section = [Box("sources", "参考来源", 100, 78, 1400, 48, 64, "accent", bold=True, height=64)]
        page = section.copy()
        y = 218
        for eid, source in sources.items():
            url = source["url"]
            label = f'[{eid}] {source["title"] or url or eid}'
            lines = _wrap(label, 85)
            has_breaks = "\n" in label
            while lines:
                if y + 84 > 785:
                    pages.append(page)
                    page, y = section.copy(), 218
                count = min(len(lines), (785 - y) // 42)
                chunk = label if (count == len(lines) and y <= 785) else _join_wrapped_slice(lines[:count], has_breaks)
                page.append(Box(
                    f"source-{eid}", chunk, 100, y, 1400, 28, 42, "ink",
                    url=url if is_http_url(url) else "", height=count * 42,
                ))
                y += count * 42 + 16
                lines = lines[count:]
        pages.append(page)

    for number, page in enumerate(pages, 1):
        page.append(Box("folio", f"{number:02d} / {len(pages):02d}", 1310, 820, 190, 22, 30, "accent", height=30))
    return pages


def _html_box(box: Box, colors: Dict[str, str]) -> str:
    tag = "a" if box.url else "div"
    href = f' href="{escape(box.url)}"' if box.url else ""
    style = (
        f"position:absolute;left:{box.x}px;top:{box.y}px;width:{box.width}px;"
        f"color:{colors[box.color]};font-size:{box.size}px;line-height:{box.line}px;"
        f"font-weight:{700 if box.bold else 400};white-space:pre-wrap;overflow-wrap:anywhere"
    )
    return f'<{tag} data-block-id="{escape(box.key)}"{href} style="{style}">{escape(box.text)}</{tag}>'


def _build_review_document(title: str, pages: List[List[Box]],
                            page_citations: List[List[str]]) -> Dict[str, Any]:
    """Convert planned edition slides into the shared ovo.deck-review/1 input shape."""
    review_pages: List[Dict[str, Any]] = []
    for index, (page, refs) in enumerate(zip(pages, page_citations), 1):
        content_boxes = [box for box in page if box.key != "folio"]
        heading = next((box.text for box in content_boxes if box.bold), "")
        body_texts = [box.text for box in content_boxes if box.text != heading]
        body_sizes = [box.size for box in content_boxes if not box.bold]
        review_blocks = [
            {
                "id": box.key,
                "role": "footer" if box.key == "folio" else ("heading" if box.bold else "text"),
                "text": box.text,
                "rect": {
                    "x": round(box.x / 1600.0, 4),
                    "y": round(box.y / 900.0, 4),
                    "w": round(box.width / 1600.0, 4),
                    "h": round(box.height / 900.0, 4),
                },
            }
            for box in page
        ]
        review_pages.append({
            "index": index,
            "label": f"{index:02d}",
            "title": heading or (title if index == 1 else f"Slide {index}"),
            "theme": "light",
            "text": "\n".join(box.text for box in content_boxes),
            "body_lines": body_texts,
            "body_font_px": min(body_sizes) if body_sizes else 22,
            "citations": refs,
            "blocks": review_blocks,
            "footer_top": round(820 / 900.0, 4),
        })
    return {"title": title, "tier": "structural-draft", "pages": review_pages}


def _theme_colors(theme: str) -> Dict[str, str]:
    colors = {"bg": "#FAFBF9", "ink": "#182D26", "accent": "#176B57"}
    home = _deck_module().myvoice_home()
    if home:
        token_path = home / "design" / "tokens.json"
        if token_path.is_file():
            tokens = json.loads(token_path.read_text(encoding="utf-8"))
            palette = tokens.get("color", {}).get("themes", {}).get(theme, {})
            for name in colors:
                value = palette.get(name, {}).get("$value", "")
                if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                    colors[name] = value
    return colors


def render_slides(stage: Path, dest: Path, document: CompiledDocument,
                   targets: List[str]) -> Dict[str, Any]:
    """Render HTML slides (builtin or My Voice) and editable PPTX from one plan."""
    deck = _deck_module()
    theme = design.choose_theme("editorial")
    colors = _theme_colors(theme)
    pages = plan_pages(document.title, document.blocks, document.sources)
    by_id = {block.key: block for block in document.blocks}
    result: Dict[str, Any] = {"theme": theme, "colors": colors, "pages": []}
    notes: List[str] = []
    page_citations: List[List[str]] = []
    for page in pages:
        used = [by_id[b.key] for b in page if b.key in by_id]
        refs = list(dict.fromkeys(eid for block in used for eid in block.citations))
        urls = list(dict.fromkeys(link for block in used for link in block.links))
        page_citations.append(refs)
        notes.append("\n".join([f'[{eid}] {document.sources[eid]["title"]} {document.sources[eid]["url"]}'
                                for eid in refs] + urls))
        result["pages"].append({"boxes": [asdict(b) for b in page], "citations": refs, "links": urls})

    review_doc = _build_review_document(document.title, pages, page_citations)
    deck_review = deck.run_deck_review(review_doc)
    result["deck_review"] = {
        "schema": deck_review.get("schema"),
        "status": deck_review.get("status"),
        "verdict": deck_review.get("verdict"),
        "counts": deck_review.get("counts"),
        "findings": deck_review.get("findings") or [],
    }

    if "deck" in targets:
        slides = [
            {
                "theme": theme,
                "html": f'<div style="position:absolute;inset:0;background:{colors["bg"]}">'
                + "".join(_html_box(box, colors) for box in page) + "</div>",
            }
            for page in pages
        ]
        explicit_myvoice = bool(os.environ.get("FOLOVO_MYVOICE_HOME") or os.environ.get("OVO_MYVOICE_HOME") or os.environ.get("MYVOICE_HOME"))
        rendered = deck._render_creative_with_myvoice({"title": document.title, "theme": theme}, slides, stage)
        if not rendered["ok"]:
            if explicit_myvoice:
                raise ValueError("缺少 My Voice HTML 渲染器，请设置 FOLOVO_MYVOICE_HOME")
            builtin = _render_builtin_slides(document.title, theme, colors, slides, stage)
            if builtin is None:
                raise ValueError("缺少 My Voice HTML 渲染器，请设置 FOLOVO_MYVOICE_HOME")
            rendered = builtin
        result["renderer"] = rendered["renderer_identity"]
        manifest = rendered["rendered_manifest"]
        manifest["html"] = str(dest / "deck.html")
        (stage / "render-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if "pptx" in targets:
        from .pptx import render_powerpoint

        render_powerpoint(stage / "deck.pptx", pages, colors, notes)
    return result
