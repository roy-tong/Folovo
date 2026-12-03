from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from folovo import deck

MYVOICE = deck.myvoice_home()
RENDERER = (Path(MYVOICE) / "registry" / "render_creative.py") if MYVOICE else None


@unittest.skipUnless(MYVOICE and RENDERER and RENDERER.is_file(),
                     "needs the My Voice creative renderer")
class CreativeThemeTest(unittest.TestCase):
    def test_named_themes_are_applied_to_html(self) -> None:
        themes = (
            "executive-editorial",
            "venture-narrative",
            "product-minimalism",
            "technical-precision",
            "research-intelligence",
            "brand-keynote",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for theme in themes:
                brief = Path(tmp) / (theme + ".json")
                out = Path(tmp) / (theme + ".html")
                brief.write_text(json.dumps({
                    "schema": "my-voice.creative-brief/1",
                    "title": "Theme test",
                    "theme": theme,
                    "slides": [{"html": "<h1>Test</h1>", "theme": "dark"}],
                }, ensure_ascii=False), encoding="utf-8")
                subprocess.run(
                    [sys.executable, str(RENDERER), "--brief", str(brief), "--out", str(out)],
                    check=True, capture_output=True, text=True,
                )
                html = out.read_text(encoding="utf-8")
                self.assertIn('data-theme="%s"' % theme, html)
                self.assertIn("--bg:", html)
                self.assertIn('data-theme="dark"', html)

    def test_legacy_aliases_resolve_to_named_themes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brief = Path(tmp) / "alias.json"
            out = Path(tmp) / "alias.html"
            brief.write_text(json.dumps({
                "schema": "my-voice.creative-brief/1",
                "title": "Alias test",
                "theme": "dark",
                "slides": [{"html": "<h1>Test</h1>"}],
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run(
                [sys.executable, str(RENDERER), "--brief", str(brief), "--out", str(out)],
                check=True, capture_output=True, text=True,
            )
            html = out.read_text(encoding="utf-8")
            self.assertIn('data-theme="brand-keynote"', html)

    def test_pure_creative_uses_creative_executable_and_final_manifest_path(self) -> None:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            result = deck._render_creative_with_myvoice(
                {"title": "Pure", "theme": "technical-precision", "id": "x"},
                [{"html": "<h1>Hello</h1>", "theme": "dark", "title": "A"}],
                package,
            )
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["renderer_identity"]["executable"].endswith("render_creative.py"))
            self.assertEqual(["custom"], result["rendered_manifest"]["page_modes"])
            self.assertEqual(str(Path(result["html"]).resolve()),
                             result["rendered_manifest"]["html"])
            html = Path(result["html"]).read_text(encoding="utf-8")
            self.assertIn('data-theme="technical-precision"', html)

    def test_mixed_deck_allows_blank_standard_theme(self) -> None:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            result = deck._render_creative_with_myvoice(
                {"title": "Mixed", "theme": "venture-narrative", "id": "x"},
                [
                    {"component": "brand.hero-statement", "mode": "standard",
                     "data": {"statement": "判断", "lede": "说明"}, "title": "A"},
                    {"html": "<h1>Custom</h1>", "theme": "dark", "title": "B"},
                ],
                package,
            )
            self.assertTrue(result["ok"], result)
            self.assertEqual(["standard", "custom"], result["rendered_manifest"]["page_modes"])
            self.assertTrue(Path(result["html"]).read_text(encoding="utf-8").count("Custom") >= 1)

    def test_unknown_theme_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brief = Path(tmp) / "bad.json"
            brief.write_text(json.dumps({
                "schema": "my-voice.creative-brief/1",
                "title": "Bad theme",
                "theme": "unknown-theme",
                "slides": [{"html": "<h1>Test</h1>"}],
            }, ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(RENDERER), "--brief", str(brief),
                 "--out", str(Path(tmp) / "bad.html"), "--check", "--json"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("theme must be one of", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
