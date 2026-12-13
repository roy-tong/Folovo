"""Animated GIF fallback tests (optional Pillow dependency)."""
from __future__ import annotations

import os
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from folovo import media
from folovo.media import FontUnavailableError, build_click_gif, resolve_font


def _fonts_available() -> bool:
    try:
        resolve_font()
    except FontUnavailableError:
        return False
    return True


@unittest.skipUnless(find_spec("PIL"), "requires folovo[gif] (Pillow)")
class ClickGifTests(unittest.TestCase):
    def test_builds_looping_click_reveal_gif(self):
        if not _fonts_available():
            self.skipTest("no CJK font installed; CI installs fonts-noto-cjk on Ubuntu")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "click.gif"
            result = build_click_gif("点击卡片查看", "这是点击后显示的内容", str(out))
            self.assertTrue(out.is_file())
            self.assertGreater(result["frames"], 1)
            self.assertEqual((result["width"], result["height"]), (600, 320))
            from PIL import Image

            with Image.open(out) as image:
                self.assertEqual("GIF", image.format)
                self.assertGreater(image.n_frames, 1)
                self.assertEqual((600, 320), image.size)

    def test_rejects_invalid_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "至少"):
                build_click_gif("标题", "详情", str(Path(tmp) / "x.gif"), width=100, height=100)


class FontResolutionTest(unittest.TestCase):
    def test_folovo_font_env_is_used_before_platform_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            font = Path(tmp) / "custom.ttf"
            font.write_bytes(b"not-a-real-font")
            with mock.patch.dict(os.environ, {media.FONT_ENV: str(font)}):
                self.assertEqual(str(font), resolve_font())

    def test_explicit_font_argument_wins_over_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "explicit.ttf"
            explicit.write_bytes(b"x")
            env_font = Path(tmp) / "env.ttf"
            env_font.write_bytes(b"y")
            with mock.patch.dict(os.environ, {media.FONT_ENV: str(env_font)}):
                self.assertEqual(str(explicit), resolve_font(str(explicit)))

    def test_missing_font_names_the_install_and_override(self):
        with mock.patch.object(media, "_FONT_CANDIDATES", ()), \
             mock.patch.object(media, "_fontconfig_match", return_value=None), \
             mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(FontUnavailableError) as caught:
                resolve_font()
        message = str(caught.exception)
        self.assertIn("FOLOVO_FONT", message)
        self.assertIn("fonts-noto-cjk", message)

    def test_gif_build_without_font_fails_with_actionable_message(self):
        if not find_spec("PIL"):
            self.skipTest("requires folovo[gif] (Pillow)")
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(media, "_FONT_CANDIDATES", ()), \
             mock.patch.object(media, "_fontconfig_match", return_value=None), \
             mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(FontUnavailableError):
                build_click_gif("标题", "详情", str(Path(tmp) / "x.gif"))


if __name__ == "__main__":
    unittest.main()
