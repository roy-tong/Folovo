"""Regression checks for platform binding, page parity, editable PPTX, WeChat HTML and atomic publication."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from folovo import editions, mcp, projects, review
from folovo.edition_slides import plan_pages
from tests.approval_support import approve


@unittest.skipUnless(find_spec("markdown_it"), "requires folovo[editions]")
class EditionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "versions"
        env = patch.dict(os.environ, FOLOVO_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.pid = projects.create_project("一次导出", platform="wechat")["id"]
        projects.write_jsonl(self.pid, "items.jsonl", [
            {"evidence_id": "E01", "title": "来源", "url": "https://example.org/page"}
        ])
        self.seed(
            "D1",
            "wechat",
            "# 主稿\n\n## 观察\n\n### 小节\n\n数据 **可靠** `v1` [E01]\n\n- 要点一\n- 要点二\n\n<script>x</script>",
        )

    def seed(self, key, platform, text):
        draft = {"id": key, "platform": platform, "markdown": text, "canonical": key == "D1"}
        record = {"id": "R-" + key, "draft_id": key, "verdict": "PASS",
                  "content_sha256": review.content_sha256(text)}
        projects.write_json(self.pid, f"drafts/{key}.json", draft)
        name = "R1" if key == "D1" else key
        projects.write_json(self.pid, f"reviews/{name}.json", record)
        approve(self.pid, key)

    def test_approved_variants_and_existing_destinations(self):
        args = {"project": self.pid, "format": "editions", "targets": ["wechat", "blog"],
                "out": str(self.out)}
        with self.assertRaisesRegex(ValueError, "blog"):
            mcp._call_tool("folovo_export", args)
        self.assertFalse(self.out.exists())
        self.seed("D1-blog", "blog", "# 博客标题\n\n博客正文 [E01]")
        mcp._call_tool("folovo_export", args)
        fragment = (self.out / "wechat.html").read_text()
        self.assertNotIn("<script>", fragment)
        # WeChat body omits leading <h1>, keeps visible plain-text reference URLs, and styles lists/code/h3.
        self.assertNotIn("<h1", fragment)
        self.assertIn("https://example.org/page", fragment)
        self.assertNotIn('href="https://example.org/page"', fragment)
        self.assertIn("<h3 style=", fragment)
        self.assertIn("<ul style=", fragment)
        self.assertIn("<li style=", fragment)
        self.assertIn("<code style=", fragment)
        self.assertIn("<strong style=", fragment)
        self.assertIn("可靠</strong>", fragment)
        # Blog keeps clean CSS classes without hardcoded inline style on bibliography.
        blog_html = (self.out / "blog.html").read_text()
        self.assertIn("博客正文", blog_html)
        self.assertIn('<section class="sources">', blog_html)
        self.assertNotIn('<p style="font-size:14px">', blog_html)
        self.assertNotIn("博客正文", fragment)
        # Manifest includes schema and full approval metadata.
        manifest = json.loads((self.out / "editions.json").read_text())
        self.assertEqual(editions.SCHEMA, manifest["schema"])
        self.assertTrue(manifest["documents"]["D1"]["approval"]["actor"])
        self.assertEqual("PASS", manifest["documents"]["D1"]["approval"]["review_verdict"])
        with self.assertRaises(FileExistsError):
            mcp._call_tool("folovo_export", args)
        variant = projects.read_json(self.pid, "drafts/D1-blog.json")
        variant["markdown"] = "changed"
        projects.write_json(self.pid, "drafts/D1-blog.json", variant)
        with self.assertRaisesRegex(ValueError, "修改"):
            editions.export_editions(self.pid, targets=["blog"])

    def test_long_blocks_tables_sources_and_no_double_wrapping(self):
        # 60-73 unit sentence previously triggered a double-wrap bug producing jagged 3-line breaks.
        sentence = "公司于 2026 年 11 月发布 Product X，定价 99 美元/月，支持 3 个并发任务。[E01]"
        evidence = {"E01": {"title": "官方发布页", "url": "https://example.org/official"}}
        blocks = editions.compile_blocks(f"# 标题\n\n## 观察\n\n{sentence}", evidence)
        pages = plan_pages("标题", blocks, {"E01": evidence["E01"]})
        content_boxes = [box for box in pages[1] if box.key == blocks[2].key]
        self.assertEqual(1, len(content_boxes))
        self.assertNotIn("\n", content_boxes[0].text)
        self.assertEqual(sentence, content_boxes[0].text)
        self.assertLessEqual(content_boxes[0].height, 120)

        body = "甲乙丙丁" * 400
        blocks = editions.compile_blocks("# 标题\n\n" + body + "\n\n|甲|乙|\n|---|---|\n|一|二|", {})
        pages = plan_pages("标题", blocks, {})
        self.assertGreater(len(pages), 3)
        self.assertIn("一  ·  二", blocks[-1].text)
        self.assertEqual(body, "".join(box.text.replace("\n", "") for p in pages for box in p
                                      if box.key == blocks[1].key))
        for page in pages:
            for box in page[:-1]:
                self.assertLessEqual(box.y + box.height, 810)
        with self.assertRaisesRegex(ValueError, "E01"):
            editions.compile_blocks("缺失 [E01]", {})

    def test_failed_builtin_renderer_leaves_no_partial_export(self):
        with patch("folovo.renderers.slides._render_builtin_slides", return_value=None):
            with self.assertRaisesRegex(ValueError, "HTML"):
                editions.export_editions(self.pid, targets=["wechat", "deck"], out=str(self.out))
        self.assertFalse(self.out.exists())

    def test_builtin_deck_renderer_works_without_mytaste_configured(self):
        clean_env = {k: v for k, v in os.environ.items()
                     if k not in ("FOLOVO_MYTASTE_HOME", "OVO_MYTASTE_HOME", "MYTASTE_HOME")}
        with patch.dict(os.environ, clean_env, clear=True):
            with patch("folovo.deck._render_creative_with_mytaste", return_value={"ok": False}):
                result = editions.export_editions(self.pid, targets=["deck"], out=str(self.out))
        self.assertTrue((self.out / "deck.html").is_file())
        html = (self.out / "deck.html").read_text(encoding="utf-8")
        self.assertIn('data-deck-mode="builtin-editorial"', html)
        self.assertNotIn('data-deck-layout="builtin-editorial"', html)
        self.assertIn('data-index="1"', html)
        self.assertIn("window.__deckLayout", html)
        manifest = json.loads((self.out / "editions.json").read_text(encoding="utf-8"))
        self.assertEqual("ovo_content.slide_renderer", manifest["presentation"]["renderer"]["provider"])
        self.assertNotEqual("INDETERMINATE", manifest["presentation"]["deck_review"]["verdict"])
        self.assertIn(manifest["presentation"]["deck_review"]["verdict"], ("PASS", "PASS_WITH_GAP", "FAIL"))
        self.assertGreaterEqual(result["pages"], 2)

    @unittest.skipUnless(find_spec("pptx"), "requires python-pptx")
    def test_native_text_matches_page_plan_and_enables_word_wrap(self):
        from pptx import Presentation
        editions.export_editions(self.pid, targets=["pptx", "wechat"], out=str(self.out))
        data = json.loads((self.out / "editions.json").read_text())
        self.assertEqual(editions.SCHEMA, data["schema"])
        self.assertIn("deck_review", data["presentation"])
        self.assertEqual("ovo.deck-review/1", data["presentation"]["deck_review"]["schema"])
        self.assertNotEqual("INDETERMINATE", data["presentation"]["deck_review"]["verdict"])
        slides = Presentation(str(self.out / "deck.pptx")).slides
        pages = data["presentation"]["pages"]
        self.assertEqual(len(slides), len(pages))
        for slide, page in zip(slides, pages):
            self.assertEqual([(b["key"], b["text"]) for b in page["boxes"]],
                             [(shape.name, shape.text) for shape in slide.shapes])
            for shape in slide.shapes:
                self.assertTrue(shape.text_frame.word_wrap)
        self.assertIn("https://example.org/page", slides[1].notes_slide.notes_text_frame.text)

    def test_plan_deck_from_document_produces_valid_deck_plan(self):
        from folovo.renderers.slides import plan_deck_from_document
        evidence = {"E01": {"title": "官方发布页", "url": "https://example.org/official"}}
        blocks = editions.compile_blocks("# 标题\n\n## 观察\n\n事实与结论明确 [E01]", evidence)
        plan = plan_deck_from_document("标题", blocks, {"E01": evidence["E01"]})
        self.assertEqual("ovo.deck-plan/1", plan.schema)
        self.assertEqual("cover", plan.pages[0].role)
        self.assertEqual("argument", plan.pages[1].role)
        self.assertEqual("appendix", plan.pages[-1].role)
        for page in plan.pages:
            self.assertTrue(any(box.role == "footer" and box.key == "folio" for box in page.boxes))
            self.assertTrue(all(box.role != "heading" for box in page.boxes))
