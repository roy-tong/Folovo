from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from folovo import agent, deck, generate, intake, knowledge, projects, review
from folovo.normalize import iso, now_utc
from tests.approval_support import approve


class DeckExportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        self.old_mytaste = os.environ.get("FOLOVO_MYTASTE_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "某公司发布会翻车，用户想写事件复盘",
            seed_type="event",
            title="某公司发布会翻车：预期管理出了什么问题",
        )
        self.pid = self.project["id"]

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        if self.old_mytaste is None:
            os.environ.pop("FOLOVO_MYTASTE_HOME", None)
        else:
            os.environ["FOLOVO_MYTASTE_HOME"] = self.old_mytaste
        self.tmp.cleanup()

    def _seed_evidence(self) -> None:
        rows = [
            ("官方发布页", "公司于 2026 年 11 月发布 Product X，定价 99 美元/月，支持 3 个并发任务。", "https://example.com/official", "official", "official"),
            ("媒体报道 A", "发布会现场演示失败，观众反馈产品响应延迟超过 10 秒。", "https://media-a.example.com/report", "rss:media-a", "rss"),
            ("媒体报道 B", "公司回应称演示环境网络问题，正式版本延迟低于 2 秒。", "https://media-b.example.com/report", "rss:media-b", "rss"),
            ("社区讨论", "开发者认为定价偏高，迁移成本可能超过节省的费用。", "https://hn.example.com/item", "hn", "forum"),
            ("竞品定价", "竞品 Product Y 定价 59 美元/月，提供 5 个并发任务。", "https://competitor.example.com/pricing", "web", "web"),
        ]
        items = []
        for index, (title, summary, url, source, kind) in enumerate(rows, start=1):
            items.append(
                {
                    "id": f"it{index}", "evidence_id": f"E{index:02d}",
                    "source": {"id": source, "name": source, "kind": kind, "lang": "zh", "weight": 1.0},
                    "title": title, "summary": summary, "url": url, "url_page": url,
                    "published_at": iso(now_utc()), "fetched_at": iso(now_utc()), "lang": "zh",
                    "category": "industry", "native": {}, "query": {}, "rank_score": 90 - index,
                    "cluster_id": "", "duplicate_of": None, "also_seen_in": [], "duplicate_count": 1,
                }
            )
        projects.write_jsonl(self.pid, "items.jsonl", items)
        facts = [
            {
                "fact_id": f"F{index:03d}", "statement": item["summary"], "evidence_ids": [f"E{index:02d}"],
                "source_id": item["source"]["id"], "source_url": item["url"], "source_title": item["title"],
                "status": "supported", "confidence": 0.8, "quote": item["summary"],
            }
            for index, item in enumerate(items, start=1)
        ]
        projects.write_jsonl(self.pid, "facts.jsonl", facts)
        projects.write_json(self.pid, "entities.json", [{"entity_id": "ENT01", "name": "Product X", "type": "product", "aliases": []}])
        projects.write_json(
            self.pid,
            "coverage.json",
            {
                "project_id": self.pid, "items": 5, "facts": 5, "independent_sources": 5,
                "official_sources": 1, "seed_sources": 0, "by_source": {}, "by_category": {},
                "gaps": ["缺少真实迁移案例"], "verdict": "PASS_WITH_GAP",
            },
        )

    def _approved(self) -> None:
        self._seed_evidence()
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=5, use_model=False)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, sections=5, use_model=False)
        generate.confirm_outline(self.pid, outline["id"])
        generate.generate_draft(self.pid, platforms=["wechat", "xiaohongshu"], use_model=False)
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")
        review.export_draft(self.pid, "D1", platform="wechat")

    def _fake_renderer(self) -> Path:
        root = Path(self.tmp.name) / "fake-mytaste"
        script = root / "tools" / "manifest-selected-renderer.py"
        script.parent.mkdir(parents=True)
        entry = root / "declarations" / "renderer.txt"
        entry.parent.mkdir()
        entry.write_text("manifest declared renderer", encoding="utf-8")
        (root / "manifest.json").write_text(json.dumps({
            "schema": "my-taste.modules/1", "version": "6.7.8",
            "modules": {"document_renderer": {
                "version": "2.3.4", "entry": "declarations/renderer.txt",
                "inputs": ["approved_content"], "outputs": ["html", "render_manifest"],
                "executables": ["tools/manifest-selected-renderer.py"],
            }},
        }), encoding="utf-8")
        script.write_text(
            """import argparse, json, pathlib
p = argparse.ArgumentParser()
p.add_argument("--brief")
p.add_argument("--out")
p.add_argument("--manifest-out")
p.add_argument("--theme")
p.add_argument("--json", action="store_true")
a = p.parse_args()
brief = json.loads(pathlib.Path(a.brief).read_text(encoding="utf-8"))
html = "<html><body>" + "".join("<section class=\\"slide\\">" + s["component"] + "</section>" for s in brief["slides"]) + "</body></html>"
pathlib.Path(a.out).write_text(html, encoding="utf-8")
pathlib.Path(a.manifest_out).write_text(json.dumps({
    "schema": "my-taste.deck-manifest/1",
    "title": brief["title"], "theme": a.theme or brief.get("theme") or "executive-editorial",
    "slide_count": len(brief["slides"]), "components": [s["component"] for s in brief["slides"]],
    "html": str(pathlib.Path(a.out).resolve()),
}), encoding="utf-8")
print(json.dumps({"ok": True, "slides": len(brief["slides"]), "html": a.out}))
""",
            encoding="utf-8",
        )
        return root

    def test_build_brief_uses_project_evidence(self) -> None:
        self._approved()
        brief = deck.build_brief(self.pid, "D1")
        self.assertEqual(brief["schema"], "my-taste.deck-brief/1")
        self.assertEqual(len(brief["slides"]), 5)
        self.assertEqual(brief["source"]["evidence_count"], 5)
        self.assertEqual(brief["source"]["fact_count"], 5)
        self.assertIn(brief["source"]["review_verdict"], ("PASS", "PASS_WITH_GAP"))
        facts = brief["slides"][-1]["data"]["facts"]
        self.assertEqual(len(facts), 2)
        self.assertTrue(all(item["id"].startswith("E") for item in facts))
        self.assertEqual(brief["slides"][-1]["data"]["variant"], "compact")
        self.assertIn("证据边界", brief["slides"][-1]["data"]["eyebrow"])
        self.assertEqual(brief["slides"][1]["data"]["output_label"], "本节证据")
        self.assertEqual(brief["slides"][1]["data"]["variant"], "focus")
        self.assertTrue(brief["slides"][1]["data"]["active_step"])
        self.assertEqual(brief["slides"][2]["data"]["variant"], "hero")
        self.assertEqual(brief["creative"]["mode"], "structural-draft")
        self.assertGreaterEqual(len(brief["slides"][1]["data"]["steps"]), 3)
        self.assertEqual(brief["slides"][2]["data"]["items"][0]["label"], "成稿")
        self.assertIn("PPTX", brief["slides"][2]["data"]["items"][3]["desc"])
        review_doc = deck.build_review_document(brief)
        last = review_doc["pages"][-1]
        self.assertTrue(last.get("boundary"))
        self.assertEqual("appendix", last["role"])
        self.assertLessEqual(last["text_chars"], 260)

    def test_unapproved_draft_is_rejected(self) -> None:
        self._seed_evidence()
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=5, use_model=False)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, sections=5, use_model=False)
        generate.confirm_outline(self.pid, outline["id"])
        generate.generate_draft(self.pid, platforms=["wechat"], use_model=False)
        with self.assertRaises(ValueError):
            deck.build_brief(self.pid, "D1")

    def test_missing_renderer_still_writes_brief(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(Path(self.tmp.name) / "empty")
        # Default auto path uses shared builtin renderer cleanly without requiring external executable
        default_res = deck.export_deck(self.pid, "D1", out=str(Path(self.tmp.name) / "default-auto"))
        self.assertTrue(default_res["ok"], default_res)
        self.assertEqual("builtin", default_res["renderer"])
        self.assertTrue(Path(default_res["html"]).exists())
        # Explicitly requesting external my-taste renderer without executable reports missing
        result = deck.export_deck(self.pid, "D1", renderer="my-taste", builtin_fallback=False)
        self.assertFalse(result["ok"])
        self.assertEqual(result["renderer"], "missing")
        self.assertTrue(Path(result["brief"]).exists())
        self.assertTrue(Path(result["notes"]).exists())
        self.assertIsNone(result["html"])

    def test_filename_decoy_does_not_replace_missing_manifest_renderer(self) -> None:
        self._approved()
        home = Path(self.tmp.name) / "decoy-mytaste"
        script = home / "registry" / "render_deck.py"
        script.parent.mkdir(parents=True)
        script.write_text("raise RuntimeError('filename guess was used')", encoding="utf-8")
        (home / "manifest.json").write_text(json.dumps({
            "schema": "my-taste.modules/1", "version": "1.0.0", "modules": {},
        }), encoding="utf-8")
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        result = deck.export_deck(self.pid, "D1", renderer="my-taste", builtin_fallback=False)
        self.assertFalse(result["ok"])
        self.assertEqual("missing", result["renderer"])
        self.assertIsNone(result["html"])

    def test_fake_renderer_produces_html_and_next_hint(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        result = deck.export_deck(self.pid, "D1")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["renderer"], "my-taste")
        self.assertTrue(Path(result["html"]).exists())
        self.assertTrue(Path(result["manifest"]).exists())
        notes = Path(result["notes"]).read_text(encoding="utf-8")
        self.assertIn("结构草稿", notes)
        project = projects.load_project(self.pid)
        self.assertEqual(project["last_deck"]["renderer"], "my-taste")

        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "done")
        self.assertEqual(step["deck_html"], result["html"])

    def test_build_brief_uses_approved_platform_variant(self) -> None:
        self._approved()
        review.review_draft(self.pid, "D1-xiaohongshu")
        approve(self.pid, "D1-xiaohongshu")
        brief = deck.build_brief(self.pid, "D1", platform="xiaohongshu")
        self.assertEqual("D1-xiaohongshu", brief["source"]["platform_variant"])

    def test_deck_requires_approval_bound_to_current_canonical_review(self) -> None:
        self._approved()
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        draft["markdown"] += "\n\n补充一句已重新送审的话。"
        draft["status"] = "draft_ready"
        projects.write_json(self.pid, "drafts/D1.json", draft)
        review.review_draft(self.pid, "D1")
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        draft["status"] = "approved"
        projects.write_json(self.pid, "drafts/D1.json", draft)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            deck.build_brief(self.pid, "D1", platform="blog")

        approve(self.pid, "D1")
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        draft["approved_review"]["content_sha256"] = ""
        projects.write_json(self.pid, "drafts/D1.json", draft)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            deck.build_brief(self.pid, "D1", platform="blog")

    def test_deck_requires_current_variant_approval_not_base_fallback(self) -> None:
        self._approved()
        review.review_draft(self.pid, "D1-xiaohongshu")
        approve(self.pid, "D1-xiaohongshu")
        variant = projects.read_json(self.pid, "drafts/D1-xiaohongshu.json", {})
        variant["markdown"] += "\n\n补充一句已重新送审的话。"
        variant["status"] = "generated"
        projects.write_json(self.pid, "drafts/D1-xiaohongshu.json", variant)
        review.review_draft(self.pid, "D1-xiaohongshu")
        variant = projects.read_json(self.pid, "drafts/D1-xiaohongshu.json", {})
        variant["status"] = "approved"
        projects.write_json(self.pid, "drafts/D1-xiaohongshu.json", variant)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            deck.build_brief(self.pid, "D1", platform="xiaohongshu")

    def test_export_deck_timeout_is_reported(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        with mock.patch.object(deck.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired(cmd="render", timeout=180)):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertEqual("timeout", result["renderer"])
        self.assertIn("180", result["error"])
        manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual("timeout", manifest["renderer"])

    def test_renderer_identity_is_recorded(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        result = deck.export_deck(self.pid, "D1")
        self.assertTrue(result["ok"], result)
        identity = result["renderer_identity"]
        executable = home / "tools" / "manifest-selected-renderer.py"
        entry = home / "declarations" / "renderer.txt"
        self.assertEqual(str(executable.resolve()), identity["executable"])
        self.assertEqual("6.7.8", identity["manifest_version"])
        self.assertEqual("2.3.4", identity["module_version"])
        self.assertEqual("sha256:" + hashlib.sha256((home / "manifest.json").read_bytes()).hexdigest(),
                         identity["manifest_sha256"])
        self.assertEqual("sha256:" + hashlib.sha256(entry.read_bytes()).hexdigest(),
                         identity["entry_sha256"])
        self.assertEqual("sha256:" + hashlib.sha256(executable.read_bytes()).hexdigest(),
                         identity["executable_sha256"])
        self.assertEqual(identity["executable_sha256"], identity["fingerprint"])
        self.assertRegex(identity["fingerprint"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual("unknown", identity["compatibility"])
        render_manifest = json.loads(Path(result["render_manifest"]).read_text(encoding="utf-8"))
        self.assertEqual("my-taste.deck-manifest/1", render_manifest["schema"])
        self.assertEqual(str(Path(result["html"]).resolve()), render_manifest["html"])

    def test_stale_html_and_render_manifest_are_not_success(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        package = projects.project_dir(self.pid) / "exports" / "deck-D1"
        package.mkdir(parents=True)
        (package / "deck.html").write_text("stale HTML", encoding="utf-8")
        (package / "render-manifest.json").write_text("stale manifest", encoding="utf-8")
        completed = subprocess.CompletedProcess(["renderer"], 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck, "mytaste_home", return_value=home), \
             mock.patch.object(deck.subprocess, "run", return_value=completed):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertEqual("error", result["renderer"])
        self.assertIsNone(result["html"])

    def test_touch_only_renderer_cannot_revalidate_stale_pair(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        first = deck.export_deck(self.pid, "D1")
        self.assertTrue(first["ok"], first)
        package = Path(first["package"])
        def touch_only(cmd, **kwargs):
            for name in ("deck.html", "render-manifest.json"):
                path = package / name
                stat = path.stat()
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000))
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck.subprocess, "run", side_effect=touch_only):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])

    def test_concurrent_final_write_cannot_complete_noop_invocation(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        first = deck.export_deck(self.pid, "D1")
        self.assertTrue(first["ok"], first)
        package = Path(first["package"])
        def concurrent_noop(cmd, **kwargs):
            def write_old_destination():
                (package / "deck.html").write_text("concurrent old-destination write", encoding="utf-8")
                stat = (package / "render-manifest.json").stat()
                os.utime(package / "render-manifest.json",
                         ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000))
            writer = threading.Thread(target=write_old_destination)
            writer.start()
            writer.join()
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck.subprocess, "run", side_effect=concurrent_noop):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])

    def test_executable_replacement_after_execution_fails_validation(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        script = home / "tools" / "manifest-selected-renderer.py"
        real_run = deck.subprocess.run
        def replace_after_render(cmd, **kwargs):
            completed = real_run(cmd, **kwargs)
            script.write_text("# replaced after renderer execution\n", encoding="utf-8")
            return completed
        with mock.patch.object(deck.subprocess, "run", side_effect=replace_after_render):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])
        self.assertRegex(result.get("error", ""), "executable|变化|changed")

    def test_second_quarantine_failure_restores_previous_pair(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        first = deck.export_deck(self.pid, "D1")
        self.assertTrue(first["ok"], first)
        html_path = Path(first["html"])
        render_manifest = Path(first["render_manifest"])
        original_html = html_path.read_bytes()
        original_manifest = render_manifest.read_bytes()
        original_replace = Path.replace

        def fail_second_quarantine(path, target):
            if path == render_manifest and Path(target).name == "previous-render-manifest.json":
                raise OSError("injected second quarantine failure")
            return original_replace(path, target)

        with mock.patch.object(Path, "replace", new=fail_second_quarantine):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIn("injected second quarantine failure", result["error"])
        self.assertTrue(html_path.is_file(), "previous HTML was lost after second quarantine failure")
        self.assertTrue(render_manifest.is_file())
        self.assertEqual(original_html, html_path.read_bytes())
        self.assertEqual(original_manifest, render_manifest.read_bytes())

    def test_renderer_success_without_output_is_error(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(self._fake_renderer())
        completed = subprocess.CompletedProcess(["renderer"], 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck.subprocess, "run", return_value=completed):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])

    def test_empty_new_html_is_not_success(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        for content in ("", " \n\t"):
            with self.subTest(content=repr(content)):
                def render_empty(cmd, **kwargs):
                    out = Path(cmd[cmd.index("--out") + 1])
                    out.write_text(content, encoding="utf-8")
                    brief = json.loads(Path(cmd[cmd.index("--brief") + 1]).read_text(encoding="utf-8"))
                    Path(cmd[cmd.index("--manifest-out") + 1]).write_text(json.dumps({
                        "schema": "my-taste.deck-manifest/1", "title": brief["title"],
                        "theme": brief["theme"], "slide_count": len(brief["slides"]),
                        "components": [slide["component"] for slide in brief["slides"]],
                        "html": str(out.resolve()),
                    }), encoding="utf-8")
                    return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
                with mock.patch.object(deck, "mytaste_home", return_value=home), \
                     mock.patch.object(deck.subprocess, "run", side_effect=render_empty):
                    result = deck.export_deck(self.pid, "D1")
                self.assertFalse(result["ok"])
                self.assertIsNone(result["html"])

    def test_new_html_without_render_manifest_is_not_success(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        def render_without_manifest(cmd, **kwargs):
            Path(cmd[cmd.index("--out") + 1]).write_text("new HTML", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck, "mytaste_home", return_value=home), \
             mock.patch.object(deck.subprocess, "run", side_effect=render_without_manifest):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])

    def test_mismatched_render_manifest_is_not_success(self) -> None:
        self._approved()
        home = self._fake_renderer()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        def render_mismatch(cmd, **kwargs):
            out = Path(cmd[cmd.index("--out") + 1])
            out.write_text("new HTML", encoding="utf-8")
            Path(cmd[cmd.index("--manifest-out") + 1]).write_text(json.dumps({
                "schema": "my-taste.deck-manifest/1", "html": str(out.resolve()),
                "slide_count": 999, "components": [],
            }), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(deck, "mytaste_home", return_value=home), \
             mock.patch.object(deck.subprocess, "run", side_effect=render_mismatch):
            result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["html"])

    def test_real_mytaste_manifest_renderer_when_explicitly_enabled(self) -> None:
        if os.environ.get("FOLOVO_TEST_REAL_MYTASTE") != "1":
            self.skipTest("set FOLOVO_TEST_REAL_MYTASTE=1 for real module acceptance")
        home = Path("/Users/tongxiarui/Documents/AI 工作台/05-工具中心/skills/my-taste")
        self.assertTrue((home / "manifest.json").is_file(), "gated real My Taste is unavailable")
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(home)
        records = {}
        for name in ("writing_engine", "creative_direction", "document_renderer"):
            record = knowledge.load_voice_module(name, home=str(home))
            self.assertTrue(record["available"], record)
            self.assertTrue(record["text"].strip())
            self.assertEqual("2.6.0", record["manifest_version"])
            self.assertEqual("1.0.0", record["module_version"])
            self.assertEqual("sha256:" + hashlib.sha256((home / "manifest.json").read_bytes()).hexdigest(),
                             record["manifest_sha256"])
            self.assertRegex(record["entry_sha256"], r"^sha256:[0-9a-f]{64}$")
            records[name] = record
        pack = generate.prompt_pack(self.pid, "draft")
        self.assertIn(records["writing_engine"]["text"].strip(), pack["system"])
        self.assertEqual(records["writing_engine"]["entry_sha256"],
                         pack["writing_engine"]["entry_sha256"])
        creative_brief = deck.build_brief(self.pid, "D1", tier="creative")
        self.assertEqual(records["creative_direction"]["entry_sha256"],
                         creative_brief["creative"]["module"]["entry_sha256"])
        self.assertEqual(records["creative_direction"]["text"],
                         creative_brief["creative"]["instructions"])
        result = deck.export_deck(self.pid, "D1")
        self.assertTrue(result["ok"], result)
        self.assertEqual("my-taste", result["renderer"])
        self.assertGreater(Path(result["html"]).stat().st_size, 0)
        self.assertEqual("2.6.0", result["renderer_identity"]["manifest_version"])
        self.assertEqual("1.0.0", result["renderer_identity"]["module_version"])
        self.assertRegex(result["renderer_identity"]["executable_sha256"], r"^sha256:[0-9a-f]{64}$")
        render_manifest = json.loads(Path(result["render_manifest"]).read_text(encoding="utf-8"))
        self.assertEqual("my-taste.deck-manifest/1", render_manifest["schema"])
        self.assertEqual(str(Path(result["html"]).resolve()), render_manifest["html"])

    def test_next_suggests_optional_deck_before_export(self) -> None:
        self._approved()
        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "done")
        self.assertEqual(step["optional_next_tool"], "folovo_export")
        self.assertEqual(step["optional_next_args"], {"format": "deck"})
        self.assertIn("folovo deck", step["optional_next_command"])

    def test_plan_from_brief_and_builtin_render_without_mytaste(self) -> None:
        from importlib.util import find_spec
        self._approved()
        os.environ["FOLOVO_MYTASTE_HOME"] = str(Path(self.tmp.name) / "empty")
        brief = deck.build_brief(self.pid, "D1", tier="professional")
        plan = deck.plan_from_brief(brief)
        self.assertEqual("ovo.deck-plan/1", plan.schema)
        self.assertEqual(len(brief["slides"]), len(plan.pages))
        for page in plan.pages:
            self.assertTrue(page.boxes)
            self.assertTrue(any(b.role == "footer" and b.key == "folio" for b in page.boxes))

        # Built-in renderer works explicitly or via builtin_fallback=True.
        out_dir = Path(self.tmp.name) / "builtin-out"
        want_pptx = bool(find_spec("pptx"))
        built = deck.render_builtin_deck(brief, out_dir, pptx=want_pptx)
        self.assertTrue(built["ok"])
        self.assertEqual("builtin", built["renderer"])
        html = Path(built["html"]).read_text(encoding="utf-8")
        self.assertIn('data-deck-mode="builtin-editorial"', html)
        self.assertIn('data-index="1"', html)
        self.assertIn("window.__deckLayout", html)
        if want_pptx:
            from pptx import Presentation
            prs = Presentation(built["pptx"])
            self.assertEqual(len(plan.pages), len(prs.slides))

        exported = deck.export_deck(self.pid, "D1", renderer="builtin")
        self.assertTrue(exported["ok"], exported)
        self.assertEqual("builtin", exported["renderer"])
        self.assertTrue(Path(exported["html"]).is_file())

        fallback = deck.export_deck(self.pid, "D1", out=str(Path(self.tmp.name) / "fb"), builtin_fallback=True)
        self.assertTrue(fallback["ok"], fallback)
        self.assertEqual("builtin", fallback["renderer"])
        self.assertTrue(Path(fallback["html"]).is_file())


if __name__ == "__main__":
    unittest.main()
