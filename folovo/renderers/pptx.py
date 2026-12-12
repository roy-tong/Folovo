"""Editable PowerPoint projection of the shared page plan."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import unquote

from .slides import DEFAULT_PPTX_FONT, Box


def render_powerpoint(path: Path, pages: List[List[Box]], colors: Dict[str, str],
                      notes: List[str], font_name: str = DEFAULT_PPTX_FONT,
                      page_media: Optional[List[List[Dict[str, str]]]] = None) -> None:
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_AUTO_SIZE
        from pptx.util import Pt
    except ImportError as exc:
        raise ValueError("可编辑 PPTX 需要安装 folovo[editions]") from exc

    def pt(px: int):
        return Pt(0.6 * px)

    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = pt(1600), pt(900)
    media_rows = page_media or [[] for _ in pages]
    for page, note, media in zip(pages, notes, media_rows):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(colors["bg"][1:])
        slide.notes_slide.notes_text_frame.text = note
        local_img = None
        for item in media or []:
            # markdown-it percent-encodes non-ASCII paths; decode before touching the filesystem.
            src = unquote(str(item.get("src") or ""))
            if src.lower().startswith("file://"):
                src = src[7:]
            candidate = Path(src).expanduser()
            if candidate.is_file() and candidate.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
                local_img = candidate
                break
        for box in page:
            # Give a modest vertical cushion so cross-OS font fallback never clips.
            box_height = max(box.height, box.line)
            box_width = min(box.width, 720) if (local_img and box.key != "folio" and not (box.bold and box.y <= 120)) else box.width
            shape = slide.shapes.add_textbox(pt(box.x), pt(box.y), pt(box_width), pt(box_height))
            shape.name = box.key
            frame = shape.text_frame
            frame.auto_size = MSO_AUTO_SIZE.NONE
            frame.word_wrap = True
            frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
            frame.text = box.text
            for paragraph in frame.paragraphs:
                paragraph.line_spacing = pt(box.line)
                paragraph.space_before = paragraph.space_after = 0
                for run in paragraph.runs:
                    if box.url:
                        run.hyperlink.address = box.url
                    run.font.name = font_name
                    run.font.size = pt(box.size)
                    run.font.bold = box.bold
                    run.font.color.rgb = RGBColor.from_string(colors[box.color][1:])
        if local_img is not None:
            slide.shapes.add_picture(str(local_img), pt(860), pt(180), width=pt(620))
    presentation.save(str(path))
