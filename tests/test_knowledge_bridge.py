"""Shared knowledge pack consumption: provenance, overlay, and explicit fallback."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import ingest, knowledge, platforms, sources


class KnowledgeBridgeTest(unittest.TestCase):
    def test_binary_material_uses_shared_document_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.docx"
            path.write_bytes(b"PK")
            module = mock.Mock()
            module.parse.return_value = {
                "text": "公共解析正文", "title": "研究报告", "backend": "markitdown",
                "metadata": {},
            }
            with mock.patch.object(knowledge, "shared_documents", return_value=module):
                got = ingest.read_file(str(path))
        self.assertEqual("公共解析正文", got["text"])
        self.assertEqual("markitdown", got["parse_backend"])
        module.parse.assert_called_once_with(path)

    def test_web_extraction_uses_shared_document_parser(self):
        module = mock.Mock()
        module.parse_web.return_value = {
            "text": "正文", "title": "标题", "backend": "trafilatura", "metadata": {},
        }
        response = mock.Mock(status=200, headers={"content-type": "text/html"})
        response.text.return_value = "<article>正文</article>"
        response.error = None
        with mock.patch.object(knowledge, "shared_documents", return_value=module), \
             mock.patch.object(ingest, "fetch", return_value=response):
            got = ingest.fetch_article("https://example.com/article")
        self.assertEqual("trafilatura", got["extract_backend"])
        self.assertEqual("正文", got["text"])

    def test_rss_runtime_executes_shared_acquisition(self):
        shared = knowledge.shared_acquisition()
        if shared is None:
            self.skipTest("ovo_content acquisition unavailable")
        feed = {"id": "test", "name": "Test", "url": "https://example.com/feed"}
        response = mock.Mock(status=200, error=None, stale=False,
                             headers={"content-type": "application/rss+xml"},
                             url=feed["url"])
        response.body = (b"<rss><channel><title>F</title><item><title>Real title</title>"
                         b"<description>Real feed item</description>"
                         b"<pubDate>Mon, 01 Dec 2026 08:00:00 GMT</pubDate>"
                         b"<link>https://example.com/t</link></item></channel></rss>")
        response.text.return_value = response.body.decode()
        with mock.patch.object(sources, "FEEDS", []), \
             mock.patch.object(sources, "fetch_cached", return_value=response), \
             mock.patch.object(shared, "fetch_rss", wraps=shared.fetch_rss) as run:
            got = sources.fetch_rss(["Real"], days=30, limit=5, feeds=[feed["url"]])
        self.assertEqual(1, len([item for item in got.items
                                 if item["source"]["id"] == "rss:custom-1"]))
        run.assert_called_once()

    def test_old_shared_acquisition_falls_back_without_crashing(self) -> None:
        old = mock.Mock(spec=[])
        xml = "<rss><channel><item><title>Compatible feed</title><link>https://example.com/a</link></item></channel></rss>"
        with mock.patch.object(knowledge, "shared_acquisition", return_value=old):
            rows = sources.parse_feed(xml)
            got = sources._shared_feed({"id": "old", "url": "https://example.com/feed"})
        self.assertEqual("Compatible feed", rows[0]["title"])
        self.assertIsNone(got)

    def test_shared_pack_supplies_editorial_profiles(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        profiles = platforms.load_profiles()
        report = platforms.knowledge_source()
        self.assertEqual(report["source"], "shared")
        self.assertTrue(report["digest"].startswith("sha256:"))
        # 编辑型意图的上限来自共享包，不是本地常量
        self.assertEqual(profiles["xiaohongshu"]["max"], 900)
        self.assertEqual(profiles["wechat"]["min"], 1500)

    def test_local_fallback_is_reported_not_hidden(self) -> None:
        original = knowledge.shared_platforms
        try:
            knowledge.shared_platforms = lambda: None
            profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 900}}
            report = knowledge.overlay(profiles)
            self.assertEqual(report["source"], "local")
            self.assertIn("not importable", report["reason"])
            self.assertEqual(profiles["xiaohongshu"]["max"], 900)
            self.assertEqual(knowledge.provenance()["source"], "local")
        finally:
            knowledge.shared_platforms = original

    def test_overlay_only_consumes_own_product_rules(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 1, "min": 0}}
        report = knowledge.overlay(profiles)
        # growovo 的小红书口径是 700，Folovo 的产品推广规则不能覆盖编辑型口径
        self.assertEqual(profiles["xiaohongshu"]["max"], 900)
        self.assertIn("xiaohongshu", report["platforms"])
        self.assertEqual(knowledge.provenance()["intent"], "editorial_insight")

    def test_overlay_consumes_compiled_policy_not_raw_rule_data(self) -> None:
        compiler = knowledge._load("policy")
        if compiler is None:
            self.skipTest("ovo_content policy unavailable")
        with mock.patch.object(compiler, "compile_policy", wraps=compiler.compile_policy) as run:
            knowledge.overlay({"xiaohongshu": {"id": "xiaohongshu", "min": 0, "max": 1}})
        self.assertTrue(run.call_count)
        self.assertEqual("xiaohongshu", run.call_args[0][0]["platform"])

    def test_ci_has_a_non_skipped_shared_consumer_job(self) -> None:
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn("shared-consumer:", workflow)
        self.assertIn("roy-tong/ovo-lab", workflow)
        self.assertIn("OVO_LAB_HOME", workflow)

    def test_loaded_pack_is_inside_the_declared_version_range(self) -> None:
        """版本固定：当前共享包必须落在 Folovo 声明的区间里，否则要报红。"""
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        report = knowledge.overlay({"xiaohongshu": {"id": "xiaohongshu"}})
        self.assertEqual("shared", report["source"])
        self.assertTrue(report["compatible"], report.get("compatibility"))
        provenance = knowledge.provenance()
        self.assertEqual("compatible", provenance["compat_state"])
        self.assertEqual(knowledge.KNOWLEDGE_PACK_RANGE, provenance["declared_range"])

    def test_pack_outside_the_declared_range_is_reported_not_hidden(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        original = knowledge.KNOWLEDGE_PACK_RANGE
        try:
            knowledge.KNOWLEDGE_PACK_RANGE = {"min": "2030.01.01", "max_exclusive": "2031.01.01"}
            profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 1, "min": 0}}
            report = knowledge.overlay(profiles)
            # 包版本对不上也要能干活：规则照样用上，但结论必须是「不兼容」
            self.assertEqual(900, profiles["xiaohongshu"]["max"])
            self.assertFalse(report["compatible"])
            self.assertEqual("below_minimum", report["compatibility"]["state"])
            self.assertFalse(knowledge.provenance()["compatible"])
        finally:
            knowledge.KNOWLEDGE_PACK_RANGE = original


if __name__ == "__main__":
    unittest.main()
