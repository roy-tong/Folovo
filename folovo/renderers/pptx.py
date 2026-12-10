"""Editable PowerPoint projection of the shared page plan."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from .slides import DEFAULT_PPTX_FONT, Box


def render_powerpoint(path: Path, pages: List[List[Box]], colors: Dict[str, str],
                      notes: List[str], font_name: str = DEFAULT_PPTX_FONT) -> None:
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
    for page, note in zip(pages, notes):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(colors["bg"][1:])
        slide.notes_slide.notes_text_frame.text = note
        for box in page:
            # Give a modest vertical cushion so cross-OS font fallback never clips.
            box_height = max(box.height, box.line)
            shape = slide.shapes.add_textbox(pt(box.x), pt(box.y), pt(box.width), pt(box_height))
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
    presentation.save(str(path))
