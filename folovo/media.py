"""Animated media fallback for WeChat articles.

The WeChat reader does not execute SMIL/JS in article bodies, so a
tap-to-reveal inline SVG stays static. This module builds the reliable
cross-client fallback: a looping GIF that demonstrates the click → reveal
interaction. Pillow is optional; a clean core install fails with an
actionable install hint.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

_FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc",
)


def _font(size: int, font_path: Optional[str] = None):
    from PIL import ImageFont

    candidates = [font_path] if font_path else []
    candidates.extend(_FONT_CANDIDATES)
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    raise ValueError("未找到中文字体；请用 --font 指定 .ttf/.ttc 路径")


def _center_text(draw, width: int, y: int, text: str, font, fill: str) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    x = (width - (bbox[2] - bbox[0])) / 2
    draw.text((x, y), text, font=font, fill=fill)


def _hint_frame(width: int, height: int, title: str, ring: int, font_path: Optional[str]):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=24, fill="#1F5F63")
    _center_text(draw, width, int(height * 0.28), title, _font(38, font_path), "#FFFFFF")
    _center_text(draw, width, int(height * 0.50), "点一下，展开内容", _font(22, font_path), "#BFE3E4")
    cx, cy = width / 2, height * 0.78
    draw.ellipse((cx - ring, cy - ring, cx + ring, cy + ring), outline="#FFFFFF", width=4)
    return img


def _detail_frame(width: int, height: int, detail: str, font_path: Optional[str]):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        (20, 20, width - 20, height - 20),
        radius=24,
        fill="#F6F7F9",
        outline="#1F5F63",
        width=3,
    )
    _center_text(draw, width, int(height * 0.28), "已展开", _font(34, font_path), "#1F5F63")
    _center_text(draw, width, int(height * 0.50), detail, _font(24, font_path), "#666666")
    _center_text(draw, width, int(height * 0.68), "点击卡片可以展开", _font(19, font_path), "#999999")
    return img


def build_click_gif(
    title: str,
    detail: str,
    out: str,
    *,
    width: int = 600,
    height: int = 320,
    duration_ms: int = 100,
    font_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a looping click → reveal GIF and return its metadata."""
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - exercised by core install
        raise ValueError("GIF 生成需要 Pillow：python3 -m pip install 'folovo[gif]'") from exc
    if width < 200 or height < 120:
        raise ValueError("GIF 尺寸至少 200x120")
    if duration_ms < 20:
        raise ValueError("GIF 帧间隔至少 20ms")
    title = (title or "点击卡片查看").strip()[:24]
    detail = (detail or "这是点击后显示的内容").strip()[:30]

    hint = _hint_frame(width, height, title, 12, font_path)
    detail_frame = _detail_frame(width, height, detail, font_path)
    frames = []
    for index in range(12):
        ring = 10 + (index % 6) * 2
        frames.append(_hint_frame(width, height, title, ring, font_path))
    for index in range(1, 9):
        frames.append(Image.blend(hint, detail_frame, index / 8))
    frames.extend([detail_frame] * 12)
    for index in range(1, 9):
        frames.append(Image.blend(detail_frame, hint, index / 8))

    target = Path(out).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        target,
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        disposal=2,
        optimize=False,
    )
    return {
        "path": str(target),
        "frames": len(frames),
        "width": width,
        "height": height,
        "duration_ms": duration_ms,
        "bytes": target.stat().st_size,
    }


def cli_media(args) -> int:
    """CLI adapter kept here so ``folovo/cli.py`` stays within its size ratchet."""
    import json
    import sys

    if getattr(args, "media_action", "") != "gif":
        print("未知 media 动作；当前支持 gif", file=sys.stderr)
        return 2
    try:
        result = build_click_gif(
            args.title or "点击卡片查看",
            args.detail or "这是点击后显示的内容",
            args.out,
            duration_ms=args.duration_ms,
            font_path=args.font,
        )
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
