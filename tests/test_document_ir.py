"""The compiled document IR keeps working in a core install without markdown-it."""
from __future__ import annotations

import unittest
from unittest import mock

from folovo import document_ir
from folovo.renderers import blog, md


def _draft(markdown: str) -> dict:
    return {
        "id": "D1",
        "platform": "wechat",
        "markdown": markdown,
        "approved_review": {
            "actor": "roy",
            "approved_at": "2026-12-10T10:00:00Z",
            "review_verdict": "PASS",
            "content_sha256": "sha256:" + "0" * 64,
            "review_id": "R1",
            "channel": "wechat",
        },
    }


EVIDENCE = {
    "E01": {"title": "来源报告", "url": "https://example.org/report"},
}


class DocumentIrFallbackTest(unittest.TestCase):
    def test_media_is_collected_from_a_paragraph(self) -> None:
        markdown = "# 标题\n\n正文带图 ![现场图](https://example.org/a.png) 和引用 [E01]。"
        document = document_ir.compile_document("pid", _draft(markdown), EVIDENCE, "标题", {})
        self.assertEqual([{"block_id": document.media[0]["block_id"],
                           "alt": "现场图", "src": "https://example.org/a.png"}],
                         document.media)

    def test_standard_library_fallback_keeps_blocks_media_and_tables(self) -> None:
        markdown = (
            "# 标题\n\n"
            "正文带图 ![现场图](https://example.org/a.png) 和引用 [E01]。\n\n"
            "| 甲 | 乙 |\n| --- | --- |\n| 一 | 二 |\n"
        )
        with mock.patch.object(document_ir, "_parse_groups",
                               side_effect=document_ir._MarkdownUnavailable()):
            document = document_ir.compile_document("pid", _draft(markdown), EVIDENCE, "标题", {})
        self.assertEqual(["E01"], document.citations)
        self.assertTrue(any(block.kind == "table" for block in document.blocks))
        self.assertTrue(document.media)
        self.assertEqual("现场图", document.media[0]["alt"])
        self.assertTrue(document.tables)
        html = blog.render_blog(document)
        self.assertIn("<html", html.lower())
        self.assertIn("正文带图", html)
        markdown_out = md.render_markdown(document, EVIDENCE)
        self.assertIn("证据附录", markdown_out)
        self.assertIn("E01 来源报告：https://example.org/report", markdown_out)

    def test_missing_citation_still_fails_in_fallback(self) -> None:
        with mock.patch.object(document_ir, "_parse_groups",
                               side_effect=document_ir._MarkdownUnavailable()):
            with self.assertRaisesRegex(ValueError, "E99"):
                document_ir.compile_document(
                    "pid", _draft("# 标题\n\n缺失 [E99]。"), EVIDENCE, "标题", {})


if __name__ == "__main__":
    unittest.main()
