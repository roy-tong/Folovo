"""Animated GIF fallback tests (optional Pillow dependency)."""
from __future__ import annotations

import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from folovo.media import build_click_gif


@unittest.skipUnless(find_spec("PIL"), "requires folovo[gif] (Pillow)")
class ClickGifTests(unittest.TestCase):
    def test_builds_looping_click_reveal_gif(self):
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


if __name__ == "__main__":
    unittest.main()
