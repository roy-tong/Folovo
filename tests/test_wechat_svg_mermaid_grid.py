"""WeChat SVG interaction, Mermaid contract and multi-image grid tests."""
from __future__ import annotations

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from folovo import knowledge
from folovo.document_ir import compile_document
from folovo.renderers import wechat

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _document(markdown: str):
    return compile_document(
        "svg-grid",
        {"id": "D1", "platform": "wechat", "markdown": markdown},
        {},
        "SVG 与网格",
        {"id": "R1", "verdict": "PASS"},
    )


class WeChatSvgMermaidGridTests(unittest.TestCase):
    def test_svg_block_keeps_motion_and_strips_executable_content(self):
        markdown = (
            "# SVG 与网格\n\n正文段落。\n\n"
            "```svg\n"
            '<svg viewBox="0 0 100 50">'
            "<script>alert(1)</script>"
            '<rect onclick="alert(2)" width="100" height="50" fill="#1F5F63">'
            '<animate attributeName="opacity" values="1;0.5;1" dur="2s" repeatCount="indefinite"/>'
            "</rect></svg>\n"
            "```\n"
        )
        document = _document(markdown)
        svg_block = next(block for block in document.blocks if block.kind == "svg")
        self.assertIn("<svg", svg_block.markup)
        self.assertIn("viewBox", svg_block.markup)
        self.assertIn("<animate", svg_block.markup)
        self.assertNotIn("<script", svg_block.markup.lower())
        self.assertNotIn("onclick", svg_block.markup.lower())

        html = wechat.render_wechat(document)
        self.assertIn("<svg", html)
        self.assertIn('data-ignore-width=""', html)
        self.assertIn("max-width:100%", html)
        self.assertIn("preserveAspectRatio", html)
        compat = knowledge._load("frontend_compat")
        self.assertTrue(compat.audit_wechat_html(html)["ok"])

    def test_fixed_width_svg_is_made_responsive_and_overflow_is_audited(self):
        compat = knowledge._load("frontend_compat")
        raw_overflow = (
            '<section><svg xmlns="http://www.w3.org/2000/svg" '
            'viewBox="0 0 760 240" width="760" height="240">'
            '<rect width="760" height="240" fill="#FBF9F5"/></svg></section>'
        )
        raw_audit = compat.audit_wechat_html(raw_overflow)
        if any(f["code"] == "wechat_svg_overflow_risk" for f in raw_audit["findings"]):
            has_svg_overflow_audit = True
        else:
            has_svg_overflow_audit = False

        markdown = (
            "# 图表防溢出\n\n正文。\n\n"
            "```svg\n"
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 240" width="760" height="240">'
            '<rect width="760" height="240" fill="#FBF9F5"/>'
            "</svg>\n"
            "```\n"
        )
        html = wechat.render_wechat(_document(markdown))
        svg_open = html[html.index("<svg"):html.index(">", html.index("<svg")) + 1]
        self.assertIn('width="100%"', svg_open)
        self.assertNotIn('width="760"', svg_open)
        self.assertNotIn('height="240"', svg_open)
        self.assertIn("max-width:100%", svg_open)
        fixed_audit = compat.audit_wechat_html(html)
        self.assertTrue(fixed_audit["ok"])
        if has_svg_overflow_audit:
            self.assertFalse(any(f["code"] == "wechat_svg_overflow_risk" for f in fixed_audit["findings"]))

    def test_svg_click_interaction_keeps_begin_click(self):
        markdown = (
            "# 点击互动\n\n正文。\n\n"
            "```svg\n"
            '<svg viewBox="0 0 200 100" xmlns="http://www.w3.org/2000/svg">'
            '<g id="hint" opacity="1" style="pointer-events:painted">'
            '<rect width="200" height="100" fill="#1F5F63"/>'
            '<animate attributeName="opacity" begin="click" dur="0.35s" from="1" to="0" fill="freeze"/>'
            "</g></svg>\n"
            "```\n"
        )
        document = _document(markdown)
        svg_block = next(block for block in document.blocks if block.kind == "svg")
        self.assertIn('begin="click"', svg_block.markup)
        self.assertIn('pointer-events:painted', svg_block.markup)
        html = wechat.render_wechat(document)
        self.assertIn('begin="click"', html)

    def test_mermaid_requires_renderer(self):
        markdown = "# 标题\n\n正文。\n\n```mermaid\ngraph TD; A-->B\n```\n"
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FOLOVO_MERMAID_RENDERER", None)
            with self.assertRaisesRegex(ValueError, "Mermaid 渲染器未配置"):
                _document(markdown)

    def test_mermaid_uses_external_renderer(self):
        with tempfile.TemporaryDirectory() as tmp:
            renderer = Path(tmp) / "renderer.py"
            renderer.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "source = sys.stdin.read()\n"
                "assert 'graph' in source\n"
                "print('<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 120 60\">"
                "<rect width=\"120\" height=\"60\" fill=\"#eee\"/>"
                "<text x=\"10\" y=\"30\">Mermaid</text></svg>')\n",
                encoding="utf-8",
            )
            renderer.chmod(0o755)
            markdown = "# 标题\n\n正文。\n\n```mermaid\ngraph TD; A-->B\n```\n"
            with patch.dict(
                os.environ,
                {"FOLOVO_MERMAID_RENDERER": f'"{__import__("sys").executable}" "{renderer}"'},
                clear=False,
            ):
                document = _document(markdown)
                html = wechat.render_wechat(document)
            self.assertIn("<svg", html)
            self.assertIn("Mermaid</text>", html)
            self.assertIn('data-ignore-width=""', html)

    def test_mermaid_renderer_failure_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            renderer = Path(tmp) / "fail.py"
            renderer.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(3)\n", encoding="utf-8")
            renderer.chmod(0o755)
            markdown = "# 标题\n\n正文。\n\n```mermaid\ngraph TD; A-->B\n```\n"
            with patch.dict(
                os.environ,
                {"FOLOVO_MERMAID_RENDERER": f'"{__import__("sys").executable}" "{renderer}"'},
                clear=False,
            ):
                with self.assertRaisesRegex(ValueError, "返回 3"):
                    _document(markdown)

    def test_consecutive_images_become_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one.png"
            second = Path(tmp) / "two.png"
            first.write_bytes(_TINY_PNG)
            second.write_bytes(_TINY_PNG)
            markdown = (
                "# 标题\n\n正文。\n\n"
                f"![图一]({first})\n\n![图二]({second})\n\n后续段落。\n"
            )
            document = _document(markdown)
            html = wechat.render_wechat(document)
            self.assertIn("width:50%", html)
            self.assertEqual(html.count('data:image/png;base64,'), 2)
            # Both the scroll wrapper and the table itself must be exempted; WeChat's
            # structure checker reads the table node, not only its section parent.
            self.assertGreaterEqual(html.count('data-ignore-width=""'), 2)
            compat = knowledge._load("frontend_compat")
            self.assertTrue(compat.audit_wechat_html(html)["ok"])

    def test_four_images_wrap_into_two_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for index in range(4):
                path = Path(tmp) / f"{index}.png"
                path.write_bytes(_TINY_PNG)
                paths.append(path)
            markdown = "# 标题\n\n正文。\n\n" + "\n\n".join(f"![图{i}]({path})" for i, path in enumerate(paths)) + "\n"
            document = _document(markdown)
            html = wechat.render_wechat(document)
            grid = html[html.index("<tbody>"):html.index("</tbody>")]
            self.assertEqual(grid.count("<tr>"), 2)
            self.assertIn("width:33%", grid)

    def test_single_image_stays_a_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.png"
            path.write_bytes(_TINY_PNG)
            document = _document(f"# 标题\n\n正文。\n\n![图一]({path})\n")
            html = wechat.render_wechat(document)
            self.assertIn("<figure", html)
            self.assertNotIn("table-layout:fixed", html)


if __name__ == "__main__":
    unittest.main()
