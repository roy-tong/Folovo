"""F-01：创意档真正调用 My Voice Creative Direction 的创意规划。

之前创意档只把模块的 SKILL.md 原样塞进 brief，然后 `slides = []` 等宿主——「等设计」
不是调用。现在 Folovo 按模块声明的输入/输出生成一份带来源的创意规划：
能从证据填的填（业务目标、受众、事实、缺口、分镜），必须人写的逐条列进 `pending`，
视觉验收条目直接读模块的评分表，一律 unchecked。

锁住的边界：
- 规划不替宿主写概念/母题/艺术指导，也不自判审美通过；
- 创意档不可用时，页面与专业版逐字一致，只有 `creative` 块如实报告降级；
- 模块在不在，专业版输出都不变。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import creative, deck, generate, intake, knowledge, projects, review
from tests.approval_support import approve

SCORECARD = """# Deck QA 评分表

## 0. 硬失败

- [ ] 无编造数据、来源、客户、经历或实测；示例/假设已标注
- [ ] 正文可读；无溢出、重叠、裁切
- [ ] 图表与正文数字一致；指标跨页口径一致

任一项未通过：**验收失败**，先修再评分。

## 1. 八维评分

- [ ] 这一条在评分区，不是硬失败
"""


def fake_module(home: Path):
    fake = mock.Mock()
    entry = home / "module.md"
    record = {
        "name": "creative_direction", "home": str(home), "text": "Creative First",
        "manifest_version": "7.0.0", "module_version": "1.4.0",
        "entry": str(entry),
        "manifest_sha256": "sha256:" + hashlib.sha256(b"manifest").hexdigest(),
        "entry_sha256": "sha256:" + hashlib.sha256(b"entry").hexdigest(),
        "executables": [],
        "inputs": ["business_goal", "audience", "fact_pack", "visual_references"],
        "outputs": ["creative_contract", "art_direction", "scene_plan", "visual_qa_contract"],
    }
    fake.load_module_record.return_value = record
    fake.discover.return_value = {
        "home": str(home), "available": {"creative_direction": True},
        "modules": {"creative_direction": {
            "version": "1.4.0", "entry": str(entry),
            "inputs": record["inputs"], "outputs": record["outputs"],
        }},
        "missing": [],
    }
    fake.load_module.return_value = record["text"]
    return fake


class CreativePlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.addCleanup(self._restore_home)
        self.project = projects.create_project(
            "某公司发布会翻车，用户想写事件复盘",
            seed_type="event",
            title="某公司发布会翻车：预期管理出了什么问题",
        )
        self.pid = self.project["id"]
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
        self.home = Path(self.tmp.name) / "myvoice"
        (self.home / "assets").mkdir(parents=True)
        (self.home / "assets" / "qa-scorecard.md").write_text(SCORECARD, encoding="utf-8")
        (self.home / "design").mkdir(parents=True)
        (self.home / "design" / "tokens.json").write_text(
            '{"name": "my-voice deck system", "version": "9.9.9"}', encoding="utf-8")

    def _restore_home(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home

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

    def _creative_brief(self):
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            return deck.build_brief(self.pid, "D1", tier="creative")

    # ---- 规划本身 ----

    def test_plan_fills_only_fields_that_have_a_source(self) -> None:
        plan = self._creative_brief()["creative"]["plan"]
        self.assertEqual(creative.SCHEMA, plan["schema"])
        self.assertEqual("1.4.0", plan["module"]["version"])
        self.assertEqual("1.4.0", plan["module"].get("module_version"))
        self.assertEqual("7.0.0", plan["module"].get("manifest_version"))
        self.assertRegex(plan["module"].get("manifest_sha256", ""), r"^sha256:[0-9a-f]{64}$")
        self.assertRegex(plan["module"].get("entry_sha256", ""), r"^sha256:[0-9a-f]{64}$")
        self.assertEqual("filled", plan["contract"]["business_objective"]["status"])
        self.assertIn("发布会翻车", plan["contract"]["business_objective"]["value"])
        self.assertEqual(["缺少真实迁移案例"], plan["contract"]["proof_gaps"]["value"])
        self.assertEqual(5, plan["inputs"]["fact_pack"]["value"])
        self.assertTrue(all(fid.startswith("F") for fid in plan["inputs"]["fact_pack"]["ids"]))
        # 需要人写的字段不能被机器代填
        for name in ("creative_concept", "visual_motif", "art_direction", "density_curve"):
            self.assertEqual("pending_author", plan["contract"][name]["status"])
            self.assertEqual("", plan["contract"][name]["value"])
            self.assertIn(name, plan["pending"])
        self.assertIn("visual_references", plan["pending"])
        self.assertEqual("pending_author", plan["status"])

    def test_scene_plan_covers_every_professional_slide_once(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            professional = deck.build_brief(self.pid, "D1", tier="professional")
            plan = deck.build_brief(self.pid, "D1", tier="creative")["creative"]["plan"]
        scenes = plan["scene_plan"]["scenes"]
        self.assertGreaterEqual(len(scenes), 2)
        self.assertEqual(len(professional["slides"]), plan["scene_plan"]["slide_count"])
        covered = []
        for scene in scenes:
            first, last = scene["slide_range"]
            self.assertEqual(last - first + 1, len(scene["pages"]))
            covered.extend(range(first, last + 1))
        self.assertEqual(list(range(1, len(professional["slides"]) + 1)), covered)
        # 每场的落地判断都标成待写，规划不代写
        self.assertTrue(all(scene["landing"]["status"] == "pending_author" for scene in scenes))

    def test_visual_qa_contract_reads_the_module_scorecard(self) -> None:
        qa = self._creative_brief()["creative"]["plan"]["visual_qa_contract"]
        criteria = [item["criterion"] for item in qa["items"]]
        self.assertEqual(3, len(criteria))
        self.assertIn("无编造数据、来源、客户、经历或实测", criteria[0])
        self.assertNotIn("这一条在评分区，不是硬失败", criteria)
        self.assertTrue(all(item["status"] == "unchecked" for item in qa["items"]))
        self.assertEqual("unchecked", qa["status"])
        self.assertEqual("numbers_traceable", qa["mechanical"][0]["check"])

    def test_missing_scorecard_is_reported_not_invented(self) -> None:
        empty = creative.visual_qa_contract(str(Path(self.tmp.name) / "nowhere"))
        self.assertEqual([], empty["items"])
        self.assertIn("qa-scorecard.md", empty["reason"])
        self.assertEqual(0, len(empty["items"]))

    # ---- 降级锁 ----

    def test_creative_off_is_identical_to_professional_pages(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=None):
            creative_brief = deck.build_brief(self.pid, "D1", tier="creative")
        professional = deck.build_brief(self.pid, "D1", tier="professional")
        self.assertEqual(json.dumps(professional["slides"], ensure_ascii=False),
                         json.dumps(creative_brief["slides"], ensure_ascii=False))
        self.assertIn("creative_unavailable", creative_brief["creative"])
        self.assertNotIn("plan", creative_brief["creative"])

    def test_professional_output_is_the_same_with_or_without_the_module(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            with_module = deck.build_brief(self.pid, "D1", tier="professional")
        with mock.patch.object(knowledge, "shared_voice_modules", return_value=None):
            without = deck.build_brief(self.pid, "D1", tier="professional")
        self.assertEqual(json.dumps(without, ensure_ascii=False, sort_keys=True),
                         json.dumps(with_module, ensure_ascii=False, sort_keys=True))

    # ---- 宿主提交按同一份规划校验 ----

    def _response(self, count: int = 3, **extra):
        body = {
            "concept": "价格与延迟两条证据线",
            "visual_references": [
                {"source": "https://example.com/design-%d" % index, "use": "留白与字号比例",
                 "type": "Editorial", "license": "仅研究"}
                for index in range(1, count + 1)
            ],
            "slides": [{"title": "价格", "mode": "Custom",
                        "html": "<main><h1>Product X</h1><p>99 美元/月</p></main>"}],
        }
        body.update(extra)
        return body

    def test_reference_bounds_come_from_the_module_contract(self) -> None:
        self.assertEqual(3, creative.REFERENCE_MIN)
        self.assertEqual(5, creative.REFERENCE_MAX)
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            with self.assertRaisesRegex(ValueError, "3–5"):
                deck.apply_creative(self.pid, "D1", self._response(count=2))
            with self.assertRaisesRegex(ValueError, "3–5"):
                deck.apply_creative(self.pid, "D1", self._response(count=6))
            broken = self._response()
            broken["visual_references"][1]["use"] = ""
            with self.assertRaisesRegex(ValueError, "要提取什么"):
                deck.apply_creative(self.pid, "D1", broken)

    def test_submission_records_plan_digest_and_open_fields(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            result = deck.apply_creative(self.pid, "D1", self._response(
                creative_motif="", visual_motif="价格标签的三种状态",
                art_direction="瑞士网格 × 发布会事故现场"))
        self.assertTrue(Path(result["plan"]).is_file())
        direction = json.loads((Path(result["package"]) / "creative-direction.json")
                               .read_text(encoding="utf-8"))
        # 宿主写了的字段不再算空白
        self.assertEqual("价格标签的三种状态", direction["contract"]["visual_motif"])
        self.assertNotIn("visual_motif", direction["open_fields"])
        self.assertIn("density_curve", direction["open_fields"])
        self.assertTrue(direction["plan"]["digest"].startswith("sha256:"))
        self.assertEqual("1.4.0", direction["plan"]["module_version"])
        # 机械比对计入记录，但验收条目仍是 unchecked；没有结构化事实时只算存在性检查
        self.assertEqual("passed_existence_only",
                         direction["visual_qa_contract"]["mechanical"][0]["status"])
        self.assertTrue(all(item["status"] == "unchecked"
                            for item in direction["visual_qa_contract"]["items"]))
        manifest = json.loads((Path(result["package"]) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(direction["plan"]["digest"], manifest["creative"]["plan_digest"])
        self.assertEqual("host", manifest["renderer"])
        self.assertEqual("7.0.0", (manifest["creative"].get("module") or {}).get("manifest_version"))
        self.assertNotIn("renderer_identity", manifest)

    @unittest.skipUnless(knowledge.shared_deck() is not None, "ovo_content.deck not importable")
    def test_creative_submission_with_a_false_count_is_refused(self) -> None:
        # 「3 个并发任务」来自已批准稿，数字门通过；数量对账仍应拦住。
        slides = [{"title": "3 个并发任务", "mode": "Custom", "role": "argument",
                   "items": 2, "text_chars": 180, "notes": "讲并发",
                   "html": "<h2>3 个并发任务</h2><p>只排了两条证据</p>"}]
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            with self.assertRaisesRegex(ValueError, "3 个"):
                deck.apply_creative(self.pid, "D1", self._response(slides=slides))
            result = deck.apply_creative(self.pid, "D1", self._response(
                slides=slides,
                audit_acknowledgement="第三条并发任务在证据页展开，本页只列两条"))
        self.assertEqual("FAIL", result["deck_review"]["verdict"])
        review = json.loads(Path(result["deck_review_path"]).read_text(encoding="utf-8"))
        self.assertEqual("第三条并发任务在证据页展开，本页只列两条",
                         review["acknowledgement"])

    def test_metric_swap_in_creative_submission_is_refused(self) -> None:
        rows = projects.read_jsonl(self.pid, "facts.jsonl")
        rows[0].update({"metric": "并发任务", "value": 3, "unit": "个"})
        rows[1].update({"metric": "响应延迟", "value": 10, "unit": "秒"})
        projects.write_jsonl(self.pid, "facts.jsonl", rows)
        slides = [{"title": "并发任务", "mode": "Custom", "role": "argument",
                   "text_chars": 180, "notes": "讲并发",
                   "html": "<main><h2>并发任务</h2><p>支持 10 个并发任务</p></main>"}]
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            with self.assertRaisesRegex(ValueError, "wrong metric"):
                deck.apply_creative(self.pid, "D1", self._response(slides=slides))

    def test_creative_submission_uses_myvoice_renderer_when_available(self) -> None:
        script = Path(self.tmp.name) / "render.py"
        script.write_text(
            "import argparse, json, pathlib\n"
            "p=argparse.ArgumentParser()\n"
            "for name in ('--brief','--out','--manifest-out'): p.add_argument(name)\n"
            "p.add_argument('--json', action='store_true')\n"
            "a=p.parse_args()\n"
            "brief=json.loads(pathlib.Path(a.brief).read_text(encoding='utf-8'))\n"
            "html='<html><body><main class=\"deck-stage\">' + ''.join(\n"
            "  '<section class=\"slide\">'+str(s.get('html') or '')+'</section>'\n"
            "  for s in brief['slides']) + '</main></body></html>'\n"
            "pathlib.Path(a.out).write_text(html, encoding='utf-8')\n"
            "pathlib.Path(a.manifest_out).write_text(json.dumps({\n"
            "  'schema':'my-voice.deck-manifest/1','title':brief.get('title') or '',\n"
            "  'theme':brief.get('theme') or 'dark','slide_count':len(brief['slides']),\n"
            "  'components':[s.get('component') for s in brief['slides']],\n"
            "  'html':str(pathlib.Path(a.out).resolve())}), encoding='utf-8')\n"
            "print(json.dumps({'ok': True}))\n", encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(script.read_bytes()).hexdigest()
        record = {"available": True, "executables": [{"path": str(script.resolve()), "sha256": digest}],
                  "home": str(self.home), "manifest_version": "7.0.0",
                  "module_version": "1.4.0"}
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)), \
             mock.patch.object(deck, "document_renderer", return_value=record), \
             mock.patch.object(deck, "renderer_identity",
                               return_value={"name": "document_renderer",
                                             "module_version": "1.4.0"}):
            result = deck.apply_creative(self.pid, "D1", self._response())
        self.assertEqual("my-voice", result["renderer"])
        manifest = json.loads((Path(result["package"]) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["custom"], manifest["page_modes"])
        self.assertTrue(Path(manifest["render_manifest"]).is_file())
        self.assertIn("deck-stage", Path(result["html"]).read_text(encoding="utf-8"))

    def test_host_required_export_writes_the_plan_with_its_pending_fields(self) -> None:
        with mock.patch.object(knowledge, "shared_voice_modules",
                               return_value=fake_module(self.home)):
            result = deck.export_deck(self.pid, "D1", render=True, tier="creative")
        self.assertFalse(result["ok"])
        self.assertEqual("host_required", result["renderer"])
        plan = json.loads(Path(result["plan"]).read_text(encoding="utf-8"))
        self.assertIn("creative_concept", plan["pending"])
        self.assertEqual(plan["pending"], result["open_fields"])
        self.assertIn("creative-plan.json", result["hint"])


if __name__ == "__main__":
    unittest.main()


class PageContractPlanTest(unittest.TestCase):
    """页面合同随规划一起交给宿主，不是等提交后再报错。"""

    def test_plan_declares_the_three_review_fields(self) -> None:
        plan = creative.build_plan(business_goal="一次发布会翻车复盘", audience="产品负责人")
        contract = plan["page_contract"]
        self.assertEqual("ovo.deck-review/1", contract["schema"])
        self.assertEqual(["label", "metrics", "blocks"], contract["required_per_page"])
        for key in ("label", "metrics", "blocks", "failure_modes"):
            self.assertIn(key, contract)
        self.assertIn("5,000 万次", contract["failure_modes"]["metrics"])
