from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import agent, deck, generate, intake, projects, review
from folovo.normalize import iso, now_utc


class DeckExportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        self.old_myvoice = os.environ.get("FOLOVO_MYVOICE_HOME")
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
        if self.old_myvoice is None:
            os.environ.pop("FOLOVO_MYVOICE_HOME", None)
        else:
            os.environ["FOLOVO_MYVOICE_HOME"] = self.old_myvoice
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
        review.approve_draft(self.pid, "D1")
        review.export_draft(self.pid, "D1", platform="wechat")

    def _fake_renderer(self) -> Path:
        root = Path(self.tmp.name) / "fake-myvoice"
        script = root / "registry" / "render_deck.py"
        script.parent.mkdir(parents=True)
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
pathlib.Path(a.manifest_out).write_text(json.dumps({"slides": len(brief["slides"])}), encoding="utf-8")
print(json.dumps({"ok": True, "slides": len(brief["slides"]), "html": a.out}))
""",
            encoding="utf-8",
        )
        return root

    def test_build_brief_uses_project_evidence(self) -> None:
        self._approved()
        brief = deck.build_brief(self.pid, "D1")
        self.assertEqual(brief["schema"], "my-voice.deck-brief/1")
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
        os.environ["FOLOVO_MYVOICE_HOME"] = str(Path(self.tmp.name) / "empty")
        result = deck.export_deck(self.pid, "D1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["renderer"], "missing")
        self.assertTrue(Path(result["brief"]).exists())
        self.assertTrue(Path(result["notes"]).exists())
        self.assertIsNone(result["html"])

    def test_fake_renderer_produces_html_and_next_hint(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYVOICE_HOME"] = str(self._fake_renderer())
        result = deck.export_deck(self.pid, "D1")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["renderer"], "my-voice")
        self.assertTrue(Path(result["html"]).exists())
        self.assertTrue(Path(result["manifest"]).exists())
        notes = Path(result["notes"]).read_text(encoding="utf-8")
        self.assertIn("结构草稿", notes)
        project = projects.load_project(self.pid)
        self.assertEqual(project["last_deck"]["renderer"], "my-voice")

        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "done")
        self.assertEqual(step["deck_html"], result["html"])

    def test_build_brief_uses_approved_platform_variant(self) -> None:
        self._approved()
        review.review_draft(self.pid, "D1-xiaohongshu")
        review.approve_draft(self.pid, "D1-xiaohongshu")
        brief = deck.build_brief(self.pid, "D1", platform="xiaohongshu")
        self.assertEqual("D1-xiaohongshu", brief["source"]["platform_variant"])

    def test_export_deck_timeout_is_reported(self) -> None:
        self._approved()
        os.environ["FOLOVO_MYVOICE_HOME"] = str(self._fake_renderer())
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
        os.environ["FOLOVO_MYVOICE_HOME"] = str(self._fake_renderer())
        result = deck.export_deck(self.pid, "D1")
        self.assertTrue(result["renderer_identity"]["fingerprint"].startswith("sha256:"))
        self.assertEqual("unknown", result["renderer_identity"]["compatibility"])

    def test_next_suggests_optional_deck_before_export(self) -> None:
        self._approved()
        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "done")
        self.assertEqual(step["optional_next_tool"], "folovo_deck")
        self.assertIn("folovo deck", step["optional_next_command"])


if __name__ == "__main__":
    unittest.main()
