"""三档 Deck 生产路径：结构草稿 / 专业版 / 创意版，含降级与验收状态。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import deck, generate, intake, knowledge, projects, review
from tests.approval_support import approve


class DeckTierTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "某公司发布会翻车，用户想写事件复盘",
            seed_type="event",
            title="某公司发布会翻车：预期管理出了什么问题",
        )
        self.pid = self.project["id"]
        self._approved()

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def _seed_evidence(self) -> None:
        rows = [
            ("官方发布页", "公司于 2026 年 11 月发布 Product X，定价 99 美元/月，支持 3 个并发任务。", "official"),
            ("媒体报道 A", "发布会现场演示失败，观众反馈产品响应延迟超过 10 秒。", "rss:media-a"),
            ("媒体报道 B", "公司回应称演示环境网络问题，正式版本延迟低于 2 秒。", "rss:media-b"),
            ("社区讨论", "开发者认为定价偏高，迁移成本可能超过节省的费用。", "hn"),
            ("竞品定价", "竞品 Product Y 定价 59 美元/月，提供 5 个并发任务。", "web"),
        ]
        items = [
            {
                "id": f"it{index}", "evidence_id": f"E{index:02d}",
                "source": {"id": source, "name": source, "kind": "web", "lang": "zh", "weight": 1.0},
                "title": title, "summary": summary, "url": f"https://example.com/{index}",
                "url_page": f"https://example.com/{index}",
                "published_at": "2026-11-20", "fetched_at": "2026-11-20", "lang": "zh",
                "category": "industry", "native": {}, "query": {}, "rank_score": 90 - index,
                "cluster_id": "", "duplicate_of": None, "also_seen_in": [], "duplicate_count": 1,
            }
            for index, (title, summary, source) in enumerate(rows, start=1)
        ]
        projects.write_jsonl(self.pid, "items.jsonl", items)
        projects.write_jsonl(self.pid, "facts.jsonl", [
            {
                "fact_id": f"F{index:03d}", "statement": item["summary"], "evidence_ids": [f"E{index:02d}"],
                "source_id": item["source"]["id"], "source_url": item["url"],
                "source_title": item["title"], "status": "supported", "confidence": 0.8,
                "quote": item["summary"],
            }
            for index, item in enumerate(items, start=1)
        ])
        projects.write_json(self.pid, "entities.json", [])
        projects.write_json(self.pid, "coverage.json", {
            "project_id": self.pid, "items": 5, "facts": 5, "independent_sources": 5,
            "official_sources": 1, "seed_sources": 0, "by_source": {}, "by_category": {},
            "gaps": ["缺少真实迁移案例"], "verdict": "PASS_WITH_GAP",
        })

    def _approved(self) -> None:
        self._seed_evidence()
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=5, use_model=False)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, sections=5, use_model=False)
        generate.confirm_outline(self.pid, outline["id"])
        generate.generate_draft(self.pid, platforms=["wechat"], use_model=False)
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")

    def test_tier_names_are_normalized(self) -> None:
        self.assertEqual(deck.normalize_tier(""), deck.DRAFT_TIER)
        self.assertEqual(deck.normalize_tier("draft"), deck.DRAFT_TIER)
        self.assertEqual(deck.normalize_tier("professional"), "professional")
        self.assertEqual(deck.normalize_tier("创意版"), "creative")
        self.assertEqual(deck.normalize_tier("nonsense"), deck.DRAFT_TIER)
        self.assertEqual(set(deck.DECK_TIERS), {"structural-draft", "professional", "creative"})

    def test_draft_tier_keeps_the_five_page_contract(self) -> None:
        brief = deck.build_brief(self.pid, "D1")
        self.assertEqual(len(brief["slides"]), 5)
        self.assertEqual(brief["creative"]["mode"], "structural-draft")
        self.assertEqual(brief["creative"]["design_tier"], "structural-draft")
        self.assertNotIn("acceptance", brief["creative"])

    def test_professional_tier_adds_agenda_sections_and_appendix(self) -> None:
        brief = deck.build_brief(self.pid, "D1", tier="professional")
        components = [slide["component"] for slide in brief["slides"]]
        self.assertEqual(brief["creative"]["design_tier"], "professional")
        self.assertGreater(len(brief["slides"]), 5)
        self.assertIn("roadmap.milestone-story", components)
        # 每节一页；大纲默认 5 节
        argument_pages = [s for s in brief["slides"]
                          if str((s.get("data") or {}).get("eyebrow", "")).startswith(("第 ", "论证 "))]
        self.assertEqual(len(argument_pages), 5)
        # 议程页覆盖每一节
        agenda = next(s for s in brief["slides"] if s["component"] == "roadmap.milestone-story")
        self.assertEqual(len(agenda["data"]["milestones"]), 5)
        # 交付页的页数与实际页数一致，不写死 5 页
        deliverables = next(s for s in brief["slides"] if s["component"] == "product.business-bento")
        self.assertEqual(deliverables["data"]["items"][3]["value"], f"{len(brief['slides'])} 页")

    def test_section_page_without_evidence_says_so(self) -> None:
        brief = deck.build_brief(self.pid, "D1", tier="professional")
        argument_pages = [s for s in brief["slides"]
                          if str((s.get("data") or {}).get("eyebrow", "")).startswith(("第 ", "论证 "))]
        flagged = [fact for page in argument_pages for fact in page["data"]["facts"]
                   if fact["source"] == "本节未标证据"]
        for fact in flagged:
            self.assertEqual(fact["status"], "unverified")
            self.assertEqual(fact["id"], "—")

    def test_creative_without_creative_direction_is_downgraded_and_reported(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=None), \
                mock.patch.object(knowledge, "_voice_home", return_value=None):
            brief = deck.build_brief(self.pid, "D1", tier="creative")
        creative = brief["creative"]
        self.assertEqual(creative["requested"], "creative")
        self.assertEqual(creative["design_tier"], "professional")
        self.assertIn("creative_unavailable", creative)
        self.assertIn("Creative Direction", creative["creative_unavailable"])
        self.assertNotIn("review", creative)

    def test_creative_tier_binds_design_system_and_waits_for_signoff(self) -> None:
        home = Path(self.tmp.name) / "mytaste"
        (home / "design").mkdir(parents=True)
        (home / "design" / "tokens.json").write_text(
            '{"name": "my-taste deck system", "version": "9.9.9"}', encoding="utf-8")
        fake = mock.Mock()
        fake.discover.return_value = {
            "home": str(home),
            "available": {"creative_direction": True, "document_renderer": True},
            "missing": [],
        }
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=fake):
            brief = deck.build_brief(self.pid, "D1", tier="creative")
        creative = brief["creative"]
        self.assertEqual(creative["design_tier"], "creative")
        self.assertEqual(creative["design_system"]["tokens_version"], "9.9.9")
        self.assertEqual(creative["review"]["status"], "pending_human_signoff")
        self.assertGreaterEqual(len(creative["acceptance"]), 4)
        self.assertNotIn("creative_unavailable", creative)
        # 创意版只准备事实材料；页面由宿主设计，不预置固定组件。
        self.assertEqual([], brief["slides"])

    def test_creative_brief_is_a_fact_pack_not_fixed_component_pages(self) -> None:
        home = Path(self.tmp.name) / "mytaste"
        (home / "design").mkdir(parents=True)
        (home / "design" / "tokens.json").write_text(
            '{"name": "my-taste deck system", "version": "9.9.9"}', encoding="utf-8")
        fake = mock.Mock()
        fake.discover.return_value = {
            "home": str(home), "available": {"creative_direction": True},
            "modules": {"creative_direction": {"entry": str(home / "module.md"), "version": "1"}},
            "missing": [],
        }
        fake.load_module.return_value = "Creative First"
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=fake):
            brief = deck.build_brief(self.pid, "D1", tier="creative")
        self.assertEqual([], brief["slides"])
        self.assertEqual("awaiting_host_design", brief["creative"]["status"])
        self.assertEqual("Creative First", brief["creative"]["instructions"])
        self.assertTrue(brief["material"]["facts"])
        self.assertNotIn("component", json.dumps(brief["material"]))

    def test_host_creative_direction_produces_free_form_real_html(self) -> None:
        response = {
            "concept": "价格与延迟两条证据线",
            "visual_references": [
                {"source": "https://example.com/design-a", "use": "留白"},
                {"source": "https://example.com/design-b", "use": "大字"},
                {"source": "https://example.com/design-c", "use": "横向对比构图"},
            ],
            "slides": [
                {"title": "价格", "mode": "Custom",
                 "html": "<main class='free-hero'><h1>Product X</h1><p>99 美元/月</p></main>"},
                {"title": "现场", "mode": "Composition",
                 "html": "<div class='free-scene'><strong>延迟 10 秒</strong></div>"},
            ],
        }
        fake = mock.Mock()
        fake.discover.return_value = {
            "home": "", "available": {"creative_direction": True},
            "modules": {"creative_direction": {"entry": "module.md", "version": "1"}},
            "missing": [],
        }
        fake.load_module.return_value = "Creative First"
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=fake):
            result = deck.apply_creative(self.pid, "D1", response)
        self.assertTrue(result["ok"])
        self.assertEqual(2, result["slides"])
        self.assertEqual("ovo_content", result["renderer"])
        html = Path(result["html"]).read_text(encoding="utf-8")
        self.assertIn("free-hero", html)
        self.assertIn("free-scene", html)
        self.assertEqual("pending_visual_qa", result["creative_status"])

    def test_host_creative_rejects_numbers_not_present_in_source_material(self) -> None:
        response = {
            "concept": "x",
            "visual_references": [{"source": "a", "use": "b"}, {"source": "c", "use": "d"},
                                  {"source": "e", "use": "f"}],
            "slides": [{"title": "x", "html": "<p>收入增长 12345%</p>"}],
        }
        fake = mock.Mock()
        fake.discover.return_value = {
            "home": "", "available": {"creative_direction": True},
            "modules": {"creative_direction": {"entry": "module.md", "version": "1"}},
            "missing": [],
        }
        fake.load_module.return_value = "Creative First"
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=fake), \
             self.assertRaisesRegex(ValueError, "12345"):
            deck.apply_creative(self.pid, "D1", response)

    @unittest.skipUnless(knowledge.shared_deck() is not None, "ovo_content.deck not importable")
    def test_export_records_the_tier_it_used(self) -> None:
        result = deck.export_deck(self.pid, "D1", render=False, tier="professional")
        self.assertEqual(result["design_tier"], "professional")
        self.assertEqual(result["tier_requested"], "professional")
        self.assertGreater(result["slides"], 5)
        self.assertEqual("ovo.deck-review/1", result["deck_review"]["schema"])
        self.assertEqual("reviewed", result["deck_review"]["status"])
        manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
        self.assertIn("deck_review", manifest)


if __name__ == "__main__":
    unittest.main()
