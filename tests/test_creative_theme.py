from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from folovo import deck

MYTASTE = deck.mytaste_home()
RENDERER = (Path(MYTASTE) / "registry" / "render_creative.py") if MYTASTE else None


@unittest.skipUnless(MYTASTE and RENDERER and RENDERER.is_file(),
                     "needs the My Taste creative renderer")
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
                    "schema": "my-taste.creative-brief/1",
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
                "schema": "my-taste.creative-brief/1",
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

    @unittest.skipUnless(deck.document_renderer().get("available"), "requires a declared legacy executable")
    def test_pure_creative_uses_declared_executable_and_final_manifest_path(self) -> None:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            result = deck._render_creative_with_mytaste(
                {"title": "Pure", "theme": "technical-precision", "id": "x"},
                [{"html": "<h1>Hello</h1>", "theme": "dark", "title": "A"}],
                package,
            )
            self.assertTrue(result["ok"], result)
            declared = {row.get("path") for row in deck.document_renderer().get("executables") or []}
            self.assertIn(result["renderer_identity"]["executable"], declared)
            self.assertEqual(["custom"], result["rendered_manifest"]["page_modes"])
            self.assertEqual(str(Path(result["html"]).resolve()),
                             result["rendered_manifest"]["html"])
            html = Path(result["html"]).read_text(encoding="utf-8")
            self.assertIn('data-theme="technical-precision"', html)

    @unittest.skipUnless(deck.document_renderer().get("available"), "requires a declared legacy executable")
    def test_mixed_deck_allows_blank_standard_theme(self) -> None:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            result = deck._render_creative_with_mytaste(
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

    @unittest.skipUnless(deck.document_renderer().get("available"), "requires a declared legacy executable")
    def test_unknown_theme_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "theme must be one of"):
                deck._render_creative_with_mytaste(
                    {"title": "Bad theme", "theme": "unknown-theme"},
                    [{"html": "<h1>Test</h1>"}],
                    Path(tmp),
                )


if __name__ == "__main__":
    unittest.main()
