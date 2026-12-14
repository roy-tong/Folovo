"""Animated media fallback for WeChat articles.

The WeChat reader does not execute SMIL/JS in article bodies, so a
tap-to-reveal inline SVG stays static. This module builds the reliable
cross-client fallback: a looping GIF that demonstrates the click → reveal
interaction. Pillow is optional; a clean core install fails with an
actionable install hint.

Chinese text needs a CJK-capable font. Resolution order: ``--font`` /
``FOLOVO_FONT``, a fixed list of platform paths, then fontconfig
(``fc-match``) on Linux. CI installs ``fonts-noto-cjk`` on Ubuntu and runs
the renderer on macOS and Windows, so all three families are exercised.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

FONT_ENV = "FOLOVO_FONT"

_FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)

_INSTALL_HINT = (
    "未找到中文字体。请用 --font 指定 .ttf/.ttc 路径，或设置 %s；"
    "Linux 可安装 fonts-noto-cjk（apt-get install -y fonts-noto-cjk）。" % FONT_ENV
)


class FontUnavailableError(ValueError):
    """No usable CJK font was found; the message names every remediation."""


def _fontconfig_match() -> Optional[str]:
    matcher = shutil.which("fc-match")
    if not matcher:
        return None
    try:
        done = subprocess.run(
            [matcher, "-f", "%{file}", "Noto Sans CJK SC:lang=zh"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    candidate = (done.stdout or "").strip()
    if done.returncode == 0 and candidate and Path(candidate).is_file():
        return candidate
    return None


def font_candidates(font_path: Optional[str] = None) -> Iterator[str]:
    """Yield font paths in resolution order, without checking existence."""
    explicit = (font_path or os.environ.get(FONT_ENV) or "").strip()
    if explicit:
        yield explicit
    yield from _FONT_CANDIDATES
    discovered = _fontconfig_match()
    if discovered:
        yield discovered


def resolve_font(font_path: Optional[str] = None) -> str:
    """Return the first readable CJK font path or raise :class:`FontUnavailableError`."""
    for candidate in font_candidates(font_path):
        if candidate and Path(candidate).expanduser().is_file():
            return str(Path(candidate).expanduser())
    raise FontUnavailableError(_INSTALL_HINT)


def _font(size: int, font_path: Optional[str] = None):
    from PIL import ImageFont

    path = resolve_font(font_path)
    try:
        return ImageFont.truetype(path, size)
    except OSError as exc:  # pragma: no cover - unreadable but existing file
        raise FontUnavailableError(
            "%s 无法作为 TrueType 字体加载：%s" % (path, exc)
        ) from exc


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


def render_svg_asset(
    source: str,
    out: str,
    *,
    fmt: str = "png",
    theme: str = "butter-cobalt",
    width: int = 0,
    height: int = 0,
    bg: str = "",
    frames: int = 12,
    fps: int = 10,
    chrome: str = "",
) -> Dict[str, Any]:
    """Render an .svg file, raw <svg> string, or visual-spec .json into PNG / GIF / MP4."""
    import json
    from . import knowledge

    svg_media = knowledge._load("svg_media")
    if svg_media is None:
        raise RuntimeError("缺少共享 SVG 媒体引擎 ovo_content.svg_media")
    raw = str(source or "").strip()
    src_path = Path(raw).expanduser()
    if src_path.is_file():
        if src_path.suffix.lower() == ".json":
            spec = json.loads(src_path.read_text(encoding="utf-8"))
            return svg_media.render_visual_spec_to_asset(
                spec, out, fmt=fmt, theme=theme, width=width, height=height, bg=bg, chrome=chrome,
            )
        raw = src_path.read_text(encoding="utf-8")
    kind = str(fmt or "png").strip().lower()
    if kind == "png":
        return svg_media.render_svg_to_png(raw, out, width=width, height=height, theme=theme, bg=bg, chrome=chrome)
    if kind == "gif":
        return svg_media.render_svg_to_gif(
            raw, out, width=width or 800, height=height, theme=theme, bg=bg, frames=frames, fps=fps, chrome=chrome,
        )
    if kind == "mp4":
        return svg_media.render_svg_to_mp4(
            raw, out, width=width or 1280, height=height, theme=theme, bg=bg, frames=max(16, frames), fps=max(12, fps), chrome=chrome,
        )
    raise ValueError(f"不支持的输出格式：{fmt}（支持 png / gif / mp4）")


def register_media_subcommands(media_sub: Any, handler: Any) -> None:
    """Register ``folovo media render`` without growing ``cli.py``."""
    r_cmd = media_sub.add_parser("render", help="把 SVG 或声明式视觉 JSON 渲染为 2x PNG、循环动图 GIF 或可选 MP4")
    r_cmd.add_argument("source", help=".svg 文件或 visual spec .json 路径")
    r_cmd.add_argument("--out", required=True, help="输出文件路径（.png / .gif / .mp4）")
    r_cmd.add_argument("--format", choices=["png", "gif", "mp4"], default="png")
    r_cmd.add_argument("--theme", default="butter-cobalt")
    r_cmd.add_argument("--width", type=int, default=0)
    r_cmd.add_argument("--height", type=int, default=0)
    r_cmd.add_argument("--bg", default="", help="背景色或 transparent")
    r_cmd.add_argument("--frames", type=int, default=12)
    r_cmd.add_argument("--fps", type=int, default=10)
    r_cmd.set_defaults(func=handler)


def cli_media(args) -> int:
    """CLI adapter kept here so ``folovo/cli.py`` stays within its size ratchet."""
    import json
    import sys

    action = getattr(args, "media_action", "")
    try:
        if action == "gif":
            result = build_click_gif(
                args.title or "点击卡片查看",
                args.detail or "这是点击后显示的内容",
                args.out,
                duration_ms=args.duration_ms,
                font_path=args.font,
            )
        elif action == "render":
            result = render_svg_asset(
                args.source, args.out, fmt=args.format, theme=args.theme,
                width=args.width, height=args.height, bg=args.bg,
                frames=args.frames, fps=args.fps,
            )
        else:
            print("未知 media 动作；当前支持 gif / render", file=sys.stderr)
            return 2
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
