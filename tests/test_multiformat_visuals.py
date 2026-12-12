"""End-to-end tests for multimodal visual pairing and tri-format frontend adaptation."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import generate, intake, knowledge, projects
from folovo.document_ir import compile_document
from folovo.renderers import blog, slides, wechat

# Valid 1x1 PNG bytes for offline local-image embedding tests.
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class MultiFormatVisualsAndCompatTests(unittest.TestCase):
    def test_wechat_blog_and_deck_render_images_and_pass_frontend_compat(self):
        compat = knowledge._load("frontend_compat")
        self.assertIsNotNone(compat)

        with tempfile.TemporaryDirectory() as tmp:
            # Chinese filename: markdown-it percent-encodes it; the renderer must decode
            # before touching the filesystem or the pasted article shows a broken image.
            img_path = Path(tmp) / "产品实拍原帧.png"
            img_path.write_bytes(_TINY_PNG)
            md = (
                "# 双目实拍方案发布\n\n"
                "## 核心性能实测\n\n"
                "> 没有经过验收的「完成」，只能算一条待验证的声明。\n\n"
                "参考 [官方文档](https://docs.example.com/spec) 与实拍数据，连续拍摄零丢帧 [E01]。\n\n"
                "- 60fps 零丢帧\n"
                "- 暗光噪点下降\n\n"
                "1. 结案报告\n"
                "2. 平台回执\n\n"
                "```bash\n"
                "folovo export-draft <project> D1 --format editions --targets wechat\n"
                "```\n\n"
                f"![双目片场实拍原帧（来源：内部实测）]({img_path})\n\n"
                "| 指标 | 实测值 | 说明 |\n"
                "| --- | --- | --- |\n"
                "| 曝光 | 0.66ms | 无运动拖影 |\n"
            )
            doc = compile_document(
                "demo",
                {"id": "D1", "platform": "wechat", "markdown": md},
                {"E01": {"title": "实拍报告", "url": "https://example.com/report"}},
                "双目实拍方案发布",
                {"id": "R1", "verdict": "PASS"},
            )

            # 1. WeChat: dark theme auto-adapts to light canvas, external link footnoted,
            #    table scroll-wrapped, local image inlined with <figure>+<figcaption>.
            wechat_html = wechat.render_wechat(doc, theme="obsidian-signal")
            self.assertNotIn("<h1", wechat_html)
            self.assertNotIn('href="https://docs.example.com/spec"', wechat_html)
            self.assertIn("https://docs.example.com/spec", wechat_html)
            self.assertIn("overflow-x:auto", wechat_html)
            self.assertIn("<figcaption", wechat_html)
            self.assertIn("data:image/png;base64,", wechat_html)
            # WeChat resets native list markers; explicit inline list-style-type survives.
            self.assertIn("list-style-type:disc", wechat_html)
            self.assertIn("list-style-type:decimal", wechat_html)
            # WeChat paints its own grey quote bar; the renderer must not add a second one.
            self.assertNotIn("<blockquote", wechat_html)
            # Editor width checker exemptions for scrollable tables and code blocks.
            self.assertIn('data-ignore-width', wechat_html)
            self.assertIn("word-break:keep-all", wechat_html)
            # Code keeps left alignment and zero spacing under WeChat's justify typography.
            self.assertIn("background:none;padding:0", wechat_html)
            self.assertIn("text-align:left;letter-spacing:0;word-spacing:0", wechat_html)
            wechat_audit = compat.audit_wechat_html(wechat_html)
            self.assertTrue(wechat_audit["ok"], wechat_audit["findings"])
            self.assertEqual("PASS", wechat_audit["verdict"], wechat_audit["findings"])

            # 2. Standalone HTML Blog: masthead, <figure>, base64 image, scroll table, PASS compat.
            blog_html = blog.render_blog(doc, theme="mocha-lacquer")
            self.assertIn('data-theme="mocha-lacquer"', blog_html)
            self.assertIn('class="ov-figure"', blog_html)
            self.assertIn('class="ov-table-wrap"', blog_html)
            self.assertIn("data:image/png;base64,", blog_html)
            blog_audit = compat.audit_article_html(blog_html)
            self.assertTrue(blog_audit["ok"], blog_audit["findings"])
            self.assertEqual("PASS", blog_audit["verdict"], blog_audit["findings"])

            # 3. HTML Deck: actually renders framed <img> visual split with base64 image & passes deck compat.
            stage = Path(tmp) / "stage"
            stage.mkdir()
            slides.render_slides(stage, stage, doc, ["deck"], theme="cloud-teal")
            deck_html = (stage / "deck.html").read_text(encoding="utf-8")
            self.assertIn("<figure", deck_html)
            self.assertIn("data:image/png;base64,", deck_html)
            deck_audit = compat.audit_deck_html(deck_html)
            self.assertTrue(deck_audit["ok"], deck_audit["findings"])

    def test_prompt_pack_includes_section_visual_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("FOLOVO_HOME")
            os.environ["FOLOVO_HOME"] = tmp
            try:
                proj = projects.create_project("工业相机方案", seed_type="product", platform="wechat", title="工业相机方案")
                pid = proj["id"]
                intake.apply_defaults(pid)
                intake.confirm_task(pid)
                projects.write_json(pid, "outlines/O1.json", {
                    "id": "O1", "status": "confirmed", "title": "工业相机方案",
                    "sections": [
                        {"heading": "硬件实拍效果", "purpose": "展示实拍画质", "key_points": ["60fps 零丢帧"]},
                        {"heading": "预算与成本占比", "purpose": "给出单一主口径", "key_points": ["总预算 848 万"]},
                    ],
                })
                pack = generate.prompt_pack(pid, "draft")
                self.assertIn("图文并茂", pack["system"])
                payload = json.loads(pack["user"])
                self.assertIn("visual_plan", payload)
                self.assertGreaterEqual(len(payload["visual_plan"]["slots"]), 3)
            finally:
                if old is None:
                    os.environ.pop("FOLOVO_HOME", None)
                else:
                    os.environ["FOLOVO_HOME"] = old


if __name__ == "__main__":
    unittest.main()
