"""Shared knowledge pack consumption: provenance, overlay, and explicit fallback."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import generate, ingest, knowledge, platforms, projects, sources


def _writing_record(home: Path, marker: str = "A"):
    home.mkdir(parents=True, exist_ok=True)
    entry = home / "declared" / ("writing-%s.txt" % marker)
    entry.parent.mkdir(exist_ok=True)
    entry.write_text("WRITING ENGINE " + marker, encoding="utf-8")
    return {
        "name": "writing_engine", "home": str(home), "text": "WRITING ENGINE " + marker,
        "manifest_version": "8.0.1", "module_version": "4.5.6-" + marker,
        "entry": str(entry), "manifest_sha256": "sha256:" + "c" * 64,
        "entry_sha256": "sha256:" + marker.lower() * 64,
        "executables": [], "inputs": ["task"], "outputs": ["written_artifact"],
    }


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
                         b"<pubDate>" + format_datetime(datetime.now(timezone.utc) - timedelta(days=1)).encode("ascii") + b"</pubDate>"
                         b"<link>https://example.com/t</link></item></channel></rss>")
        response.text.return_value = response.body.decode()
        with mock.patch.object(sources, "FEEDS", []), \
             mock.patch.object(sources, "fetch_cached", return_value=response), \
             mock.patch.object(shared, "fetch_rss", wraps=shared.fetch_rss) as run:
            got = sources.fetch_rss(["Real"], days=30, limit=5, feeds=[feed["url"]])
        self.assertEqual(1, len([item for item in got.items
                                 if item["source"]["id"] == "rss:custom-1"]))
        run.assert_called_once()

    def test_hn_runtime_executes_shared_acquisition(self):
        shared = knowledge.shared_acquisition()
        if shared is None or not callable(getattr(shared, "fetch_hn_search", None)):
            self.skipTest("ovo_runtime.acquisition unavailable")
        payload = json.dumps({"hits": [{
            "objectID": "1", "title": "HN title", "story_text": "HN story",
            "url": "https://example.com/hn", "author": "a", "points": 10,
            "num_comments": 2, "created_at": "2026-12-01T00:00:00Z",
        }]}).encode("utf-8")
        response = mock.Mock(status=200, error=None, headers={"content-type": "application/json"},
                             url="https://hn.algolia.com/api/v1/search_by_date")
        response.body = payload
        response.text.return_value = payload.decode("utf-8")
        with mock.patch.object(sources, "fetch_cached", return_value=response), \
             mock.patch.object(shared, "fetch_hn_search", wraps=shared.fetch_hn_search) as run:
            got = sources.fetch_hn(["HN title"], days=30, limit=5)
        self.assertEqual(1, len(got.items))
        self.assertEqual("HN title", got.items[0]["title"])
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
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"FOLOVO_HOME": home}), \
             mock.patch.object(knowledge, "shared_platforms", return_value=None):
            profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 900}}
            report = knowledge.overlay(profiles)
            self.assertEqual(report["source"], "local")
            self.assertIn("not importable", report["reason"])
            self.assertEqual(profiles["xiaohongshu"]["max"], 900)
            self.assertEqual(knowledge.provenance()["source"], "local")

    def test_shared_rules_are_actually_applied_and_traceable(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 1, "min": 0}}
        report = knowledge.overlay(profiles)
        self.assertGreater(report["overridden"], 0)
        self.assertTrue(report["applied_rules"])
        self.assertTrue(all(rule_id.startswith("folovo.") for rule_id in report["applied_rules"]))
        self.assertIn("xiaohongshu", report["platforms"])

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

    def test_manifest_writing_engine_reaches_prompt_and_draft_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "my-taste"
            home.mkdir()
            entry = home / "declared" / "writing.txt"
            entry.parent.mkdir()
            entry.write_text("ignored filename", encoding="utf-8")
            record = {
                "name": "writing_engine", "home": str(home),
                "text": "MANIFEST WRITING ENGINE: preserve actual sources",
                "manifest_version": "8.0.1", "module_version": "4.5.6",
                "entry": str(entry),
                "manifest_sha256": "sha256:" + "a" * 64,
                "entry_sha256": "sha256:" + "b" * 64,
                "executables": [], "inputs": ["task"], "outputs": ["written_artifact"],
            }
            module = mock.Mock()
            module.load_module_record.return_value = record
            with mock.patch.dict(os.environ, {
                "FOLOVO_HOME": str(Path(tmp) / "folovo"),
                "FOLOVO_MYTASTE_HOME": str(home),
                "FOLOVO_MYVOICE_HOME": str(home),
            }), mock.patch.object(knowledge, "shared_voice_modules", return_value=module):
                project = projects.create_project("写一份有来源的草稿", title="Writing identity")
                pack = generate.prompt_pack(project["id"], "draft")
                self.assertIn(record["text"], pack["system"])
                self.assertEqual("8.0.1", pack["writing_engine"]["manifest_version"])
                self.assertEqual("4.5.6", pack["writing_engine"]["module_version"])
                self.assertEqual(record["entry_sha256"], pack["writing_engine"]["entry_sha256"])
                draft = generate.apply_response(project["id"], "draft", {
                    "markdown": "# 草稿\n\n只写输入中已有的事实。",
                    "host_context_revision": pack["host_context_revision"],
                    "prompt_sha256": pack.get("prompt_sha256"),
                    "writing_engine": pack["writing_engine"],
                })
            self.assertEqual(pack["writing_engine"], draft["writing_engine"])
            calls = [call for call in module.load_module_record.call_args_list
                     if call.args and call.args[0] == "writing_engine"]
            self.assertTrue(calls)
            self.assertTrue(all(call.kwargs.get("home") == str(home) for call in calls))

    def test_host_draft_and_variant_without_issued_prompt_stay_unattributed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "my-taste"
            module = mock.Mock()
            module.load_module_record.return_value = _writing_record(home)
            with mock.patch.dict(os.environ, {
                "FOLOVO_HOME": str(Path(tmp) / "folovo"),
                "FOLOVO_MYTASTE_HOME": str(home),
                "FOLOVO_MYVOICE_HOME": str(home),
            }), mock.patch.object(knowledge, "shared_voice_modules", return_value=module):
                project = projects.create_project("直接提交，没有 prompt", title="No prompt")
                draft = generate.apply_response(project["id"], "draft", {"markdown": "# 直接草稿"})
                self.assertNotIn("writing_engine", draft)
                variant = generate.apply_response(project["id"], "platform_adapt", {
                    "platform": "wechat", "markdown": "# 直接变体",
                })
                self.assertNotIn("writing_engine", variant)
            module.load_module_record.assert_not_called()

    def test_host_draft_binds_prompt_a_when_module_changes_to_b(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "my-taste"
            record_a = _writing_record(home, "A")
            record_b = _writing_record(home, "B")
            module = mock.Mock()
            module.load_module_record.return_value = record_a
            with mock.patch.dict(os.environ, {
                "FOLOVO_HOME": str(Path(tmp) / "folovo"),
                "FOLOVO_MYTASTE_HOME": str(home),
                "FOLOVO_MYVOICE_HOME": str(home),
            }), mock.patch.object(knowledge, "shared_voice_modules", return_value=module):
                project = projects.create_project("绑定签发时的模块", title="Prompt A")
                pack = generate.prompt_pack(project["id"], "draft")
                module.load_module_record.return_value = record_b
                response = {
                    "markdown": "# 使用 prompt A 的草稿",
                    "host_context_revision": pack["host_context_revision"],
                    "prompt_sha256": pack.get("prompt_sha256"),
                    "writing_engine": pack["writing_engine"],
                }
                draft = generate.apply_response(project["id"], "draft", response)
                self.assertEqual(record_a["entry_sha256"], draft["writing_engine"]["entry_sha256"])
                self.assertTrue(draft.get("writing_prompt_sha256"))
                self.assertEqual(pack.get("prompt_sha256"), draft["writing_prompt_sha256"])
                self.assertEqual(1, module.load_module_record.call_count)
                with self.assertRaisesRegex(ValueError, "prompt|Writing Engine|writing_engine"):
                    generate.apply_response(project["id"], "draft", dict(
                        response, writing_engine=knowledge.voice_identity(record_b)))

    def test_host_variant_binds_prompt_a_when_module_changes_to_b(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "my-taste"
            record_a = _writing_record(home, "A")
            record_b = _writing_record(home, "B")
            module = mock.Mock()
            module.load_module_record.return_value = record_a
            with mock.patch.dict(os.environ, {
                "FOLOVO_HOME": str(Path(tmp) / "folovo"),
                "FOLOVO_MYTASTE_HOME": str(home),
                "FOLOVO_MYVOICE_HOME": str(home),
            }), mock.patch.object(knowledge, "shared_voice_modules", return_value=module):
                project = projects.create_project("变体也绑定签发模块", title="Variant prompt A")
                generate.apply_response(project["id"], "draft", {"markdown": "# canonical"})
                module.load_module_record.reset_mock()
                pack = generate.prompt_pack(project["id"], "platform_adapt", platform="wechat")
                module.load_module_record.return_value = record_b
                variant = generate.apply_response(project["id"], "platform_adapt", {
                    "platform": "wechat", "markdown": "# 使用 prompt A 的变体",
                    "host_context_revision": pack["host_context_revision"],
                    "prompt_sha256": pack.get("prompt_sha256"),
                    "writing_engine": pack["writing_engine"],
                })
                self.assertEqual(record_a["entry_sha256"], variant["writing_engine"]["entry_sha256"])
                self.assertEqual(pack.get("prompt_sha256"), variant.get("writing_prompt_sha256"))
                self.assertEqual(1, module.load_module_record.call_count)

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


class ModuleBoundaryTest(unittest.TestCase):
    def test_voice_and_taste_modules_are_separate_capabilities(self):
        from folovo import knowledge

        self.assertEqual(("voice_profile", "writing_engine"), knowledge.VOICE_MODULES)
        self.assertEqual(("creative_direction", "document_renderer"), knowledge.TASTE_MODULES)
        self.assertEqual("voice", knowledge.module_kind("writing_engine"))
        self.assertEqual("taste", knowledge.module_kind("document_renderer"))
        with self.assertRaises(ValueError):
            knowledge.module_kind("unknown")


class SplitManifestTest(unittest.TestCase):
    def _home(self, root):
        home = root / "skills" / "my-taste"
        home.mkdir(parents=True)
        (home / "voice.md").write_text("voice module", encoding="utf-8")
        (home / "taste.md").write_text("taste module", encoding="utf-8")
        return home

    def test_voice_and_taste_can_ship_independent_manifests(self):
        import json
        import tempfile
        from folovo import knowledge

        with tempfile.TemporaryDirectory() as tmp:
            home = self._home(Path(tmp))
            (home / "voice-manifest.json").write_text(json.dumps({
                "schema": "my-voice.modules/1", "version": "1.2.0",
                "modules": {"voice_profile": {
                    "version": "1.2.0", "entry": "voice.md",
                    "inputs": ["feedback"], "outputs": ["voice"],
                }},
            }), encoding="utf-8")
            (home / "taste-manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "2.1.0",
                "modules": {"document_renderer": {
                    "version": "2.1.0", "entry": "taste.md",
                    "inputs": ["deck_plan"], "outputs": ["html"],
                }},
            }), encoding="utf-8")
            voice = knowledge.load_voice_module("voice_profile", home=str(home))
            taste = knowledge.load_voice_module("document_renderer", home=str(home))
        self.assertTrue(voice["available"])
        self.assertTrue(taste["available"])
        self.assertEqual("voice", voice["manifest_kind"])
        self.assertEqual("taste", taste["manifest_kind"])
        self.assertTrue(voice["manifest_path"].endswith("voice-manifest.json"))
        self.assertTrue(taste["manifest_path"].endswith("taste-manifest.json"))

    def test_combined_manifest_is_still_the_fallback(self):
        import json
        import tempfile
        from folovo import knowledge

        with tempfile.TemporaryDirectory() as tmp:
            home = self._home(Path(tmp))
            (home / "manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "3.0.0",
                "modules": {
                    "voice_profile": {"version": "1", "entry": "voice.md",
                                      "inputs": [], "outputs": []},
                    "document_renderer": {"version": "2", "entry": "taste.md",
                                          "inputs": [], "outputs": []},
                },
            }), encoding="utf-8")
            voice = knowledge.load_voice_module("voice_profile", home=str(home))
            taste = knowledge.load_voice_module("document_renderer", home=str(home))
        self.assertTrue(voice["available"])
        self.assertTrue(taste["available"])
        self.assertTrue(voice["manifest_path"].endswith("manifest.json"))
