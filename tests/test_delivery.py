from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from folovo import agent, delivery, knowledge, projects

requires_shared_deck = unittest.skipUnless(
    knowledge.shared_deck() is not None,
    "needs the shared ovo_content.deck reviewer (install ovo-lab)")


FACTS = [
    ("F001", "Why Now 市场窗口 需求成熟，AI 支出进入管理范围"),
    ("F002", "Problem 客户 痛点 缺口，现有方案不够"),
    ("F003", "Product 产品 首发 交付，First offering"),
    ("F004", "Competition 竞争 护城河 差异，structural advantage"),
    ("F005", "Business Model 商业模型 单位经济 财务，贡献毛利"),
    ("F006", "Traction 证据 技术 Verovo，市场证据"),
    ("F007", "Go-to-Market GTM 里程碑 扩张，停止条件"),
    ("F008", "Founder 团队 融资 资金 用途，Fundraising"),
]

SECTIONS = [
    ("Why Now", "市场窗口成熟", ["市场窗口", "需求成熟"]),
    ("The Problem", "专业交付存在缺口", ["客户", "痛点"]),
    ("Product Portfolio", "首发产品与交付边界", ["产品", "首发"]),
    ("Market Selection", "竞争与结构性差异", ["竞争", "护城河"]),
    ("Business Model", "商业模型与单位经济", ["财务", "毛利"]),
    ("Traction", "证据与技术基础", ["证据", "Verovo"]),
    ("Go-to-Market", "GTM 与里程碑", ["里程碑", "扩张"]),
    ("Fundraising", "团队与融资用途", ["融资", "资金"]),
]


class DeliveryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.pid = "p0-delivery-test"
        projects.create_project(
            "OVO Lab seed BP", seed_type="text", title="OVO Lab V4.0",
            project_id=self.pid, platform="bp-deck", audience="种子轮投资人", intent="deck",
        )
        projects.write_jsonl(self.pid, "facts.jsonl", [
            {"id": fid, "statement": text} for fid, text in FACTS
        ])
        projects.write_json(self.pid, "outlines/O1.json", {
            "id": "O1", "status": "confirmed", "title": "OVO Lab V4.0",
            "sections": [
                {"heading": head, "purpose": purpose, "key_points": points,
                 "evidence_ids": [FACTS[index][0]]}
                for index, (head, purpose, points) in enumerate(SECTIONS)
            ],
        })
        # A deck that maps every coverage item to a page. Geometry is present so
        # the design check can reach "ready" in this fixture.
        pages = []
        for index, (head, purpose, points) in enumerate(SECTIONS, start=1):
            pages.append({
                "index": index,
                "title": head,
                "role": "argument",
                "theme": "dark" if index % 2 else "light",
                "text": " ".join([head, purpose] + points),
                "text_chars": 120,
                "claim": purpose,
                "body_font_px": 20,
                "geometry": {"x": 80, "y": 120, "w": 1440, "h": 620},
            })
        projects.write_json(self.pid, "exports/deck-D1/deck-review.json", {
            "document": {
                "schema": "ovo.deck-review/1", "mode": "creative",
                "canvas": {"width": 1600, "height": 900},
                "pages": pages,
                "spine": [{"id": "S%02d" % i, "pages": [i], "takeaway": SECTIONS[i - 1][1]}
                          for i in range(1, 9)],
            },
            "result": {"verdict": "PASS", "findings": [], "unchecked": []},
        })

    def tearDown(self) -> None:
        os.environ.pop("FOLOVO_HOME", None)
        self.tmp.cleanup()

    def _gold(self) -> Path:
        path = Path(self.tmp.name) / "coverage-gold.json"
        path.write_text(json.dumps({
            "items": [{"id": "C%02d" % i, "question": SECTIONS[i - 1][1], "required": True}
                      for i in range(1, 9)]
        }, ensure_ascii=False), encoding="utf-8")
        return path

    def _result(self) -> Path:
        html = Path(self.tmp.name) / "artifact.html"
        html.write_text("<html><body>fixture</body></html>", encoding="utf-8")
        import hashlib
        digest = "sha256:" + hashlib.sha256(html.read_bytes()).hexdigest()
        request_path = Path(self.tmp.name) / "projects" / self.pid / "design_request.json"
        request_digest = ""
        if request_path.exists():
            request_digest = str(json.loads(request_path.read_text(encoding="utf-8")).get("digest") or "")
        path = Path(self.tmp.name) / "design-result.json"
        path.write_text(json.dumps({
            "html": str(html), "html_sha256": digest,
            "design_request_digest": request_digest,
            "measurement_source": {"kind": "browser", "engine": "test", "html_sha256": digest},
            "renderer": {"name": "my-voice", "version": "2.5.0", "fingerprint": "sha256:test"},
            "references": [
                {"source": "ref-a", "use": "构图", "analysis": "借用网格与留白"},
                {"source": "ref-b", "use": "字号", "analysis": "借用标题比例"},
                {"source": "ref-c", "use": "动效", "analysis": "借用低频转场"},
            ],
            "motion": {"register": "low", "implemented": True},
            "deck_document": {
                "html_sha256": digest,
                "schema": "ovo.deck-review/1", "mode": "creative",
                "canvas": {"width": 1600, "height": 900},
                "pages": [
                    {"index": i, "title": SECTIONS[i - 1][0], "role": "argument",
                     "theme": "dark", "text_chars": 120, "claim": SECTIONS[i - 1][1],
                     "body_font_px": 20, "label": str(i),
                     "blocks": [{"role": "text", "text": "正文", "font": 20,
                                                 "rect": {"x": 0.08, "y": 0.12, "w": 0.84, "h": 0.72}}],
                     "geometry": {"x": 0.08, "y": 0.12, "w": 0.84, "h": 0.72}}
                    for i in range(1, 9)
                ],
                "spine": [
                    {"id": "S%02d" % i, "section": SECTIONS[i - 1][0], "pages": [i],
                     "takeaway": SECTIONS[i - 1][1]}
                    for i in range(1, 9)
                ],
            },
            "pages": [
                {"intent": "data", "takeaway": SECTIONS[i - 1][1],
                 "coverage_ids": ["C%02d" % i],
                 "measurements": {"body_font_px": 20, "fill": 0.72}}
                for i in range(1, 9)
            ],
        }, ensure_ascii=False), encoding="utf-8")
        return path

    def test_coverage_spine_path_and_request(self) -> None:
        coverage = delivery.build_coverage(self.pid)
        self.assertEqual(coverage["schema"], delivery.COVERAGE_SCHEMA)
        self.assertEqual(coverage["summary"]["required"], 8)
        self.assertEqual(coverage["summary"]["covered"], 8)
        self.assertEqual(coverage["summary"]["coverage_rate"], 1.0)

        spine = delivery.build_spine(self.pid)
        self.assertEqual(spine["schema"], delivery.SPINE_SCHEMA)
        self.assertEqual(len(spine["sections"]), 8)
        self.assertTrue(all(row["takeaway"] for row in spine["sections"] if row["takeaway_required"]))

        path = delivery.select_path(self.pid)
        self.assertEqual(path["path"], "freeform")

        request = delivery.build_design_request(self.pid)
        self.assertEqual(request["schema"], delivery.REQUEST_SCHEMA)
        self.assertEqual(request["path"], "freeform")
        self.assertEqual(request["status"], "pending_author")
        self.assertEqual(len(request["coverage"]["items"]), 8)

    @requires_shared_deck
    def test_design_check_and_ready_accept(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        check = delivery.check_design_result(self.pid, str(self._result()))
        self.assertEqual(check["verdict"], "ready")
        self.assertEqual(check["summary"]["coverage_mapped"], 8)

        gold = self._gold()
        coverage_check = delivery.check_coverage(self.pid, str(gold))
        self.assertEqual(coverage_check["verdict"], "PASS")

        ready = delivery.mark_ready(self.pid)
        self.assertTrue(ready["ok"])
        self.assertEqual(ready["state"], "ready")

        accepted = delivery.record_acceptance(self.pid, True, "roy", reason="sent to investor")
        self.assertEqual(accepted["state"], "accepted")
        self.assertFalse(accepted["false_ready"])
        project = projects.load_project(self.pid)
        project["status"] = "exported"
        project["last_deck"] = {"html": ready["delivery"]["ready"]["snapshot"]["html"]["path"]}
        projects.save_project(project)
        self.assertEqual("done", agent.next_step(self.pid)["stage"])
        self.assertEqual("completed", agent.task_result(self.pid)["status"])
        Path(project["last_deck"]["html"]).write_text("changed", encoding="utf-8")
        self.assertEqual("accepted_stale", agent.next_step(self.pid)["delivery_state"])
        self.assertEqual("partial_result", agent.task_result(self.pid)["status"])

    @requires_shared_deck
    def test_false_ready_is_recorded(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        delivery.check_design_result(self.pid, str(self._result()))
        delivery.check_coverage(self.pid, str(self._gold()))
        delivery.mark_ready(self.pid)
        rejected = delivery.record_acceptance(self.pid, False, "roy", reason="images not relevant")
        self.assertEqual(rejected["state"], "rejected")
        self.assertTrue(rejected["false_ready"])
        summary = delivery.false_ready_summary()
        self.assertEqual(summary["summary"]["false_ready"], 1)

    def test_design_check_blocks_missing_coverage(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result["pages"] = result["pages"][:2]
        path = Path(self.tmp.name) / "partial.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "coverage_unmapped" for f in check["findings"]))

    def test_partial_coverage_is_not_ready(self) -> None:
        # Drop one page so C03 is only partial; coverage-check must not PASS.
        projects.write_json(self.pid, "exports/deck-D1/deck-review.json", {
            "document": {
                "schema": "ovo.deck-review/1", "mode": "creative",
                "canvas": {"width": 1600, "height": 900},
                "pages": [{"index": 1, "title": "Why Now", "role": "argument",
                           "theme": "dark", "text": "Why Now 市场窗口", "text_chars": 40,
                           "claim": "市场窗口成熟", "body_font_px": 20,
                           "geometry": {"x": 80, "y": 120, "w": 1440, "h": 620}}],
                "spine": [{"id": "S01", "section": "why", "pages": [1],
                           "takeaway": "市场窗口成熟"}],
            },
            "result": {"verdict": "PASS", "findings": [], "unchecked": []},
        })
        coverage = delivery.build_coverage(self.pid)
        self.assertGreater(coverage["summary"]["partial"], 0)
        gold = self._gold()
        checked = delivery.check_coverage(self.pid, str(gold))
        self.assertNotEqual(checked["verdict"], "PASS")
        # Even if a design result looks ready, partial coverage blocks Ready.
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        delivery.check_design_result(self.pid, str(self._result()))
        ready = delivery.mark_ready(self.pid)
        self.assertFalse(ready["ok"])
        self.assertEqual(ready["state"], "blocked")

    def test_low_font_and_underfill_block_ready(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result["pages"][0]["measurements"]["body_font_px"] = 12
        result["pages"][0]["measurements"]["fill"] = 0.3
        path = Path(self.tmp.name) / "low-font.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        codes = {row["code"] for row in check["findings"]}
        self.assertIn("type_below_floor", codes)
        self.assertIn("page_underfilled", codes)

    def test_missing_deck_document_blocks_ready(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result.pop("deck_document", None)
        path = Path(self.tmp.name) / "no-deck-doc.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "deck_review_missing" for f in check["findings"]))

    def test_artifact_hash_mismatch_blocks_ready(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result["html_sha256"] = "sha256:deadbeef"
        path = Path(self.tmp.name) / "bad-hash.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "artifact_hash_mismatch" for f in check["findings"]))

    def test_parse_layout_dom(self) -> None:
        import html as html_lib
        rows = [{"index": 1, "body_font_px": 20, "geometry": {"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.7}}]
        dom = '<html data-deck-layout="%s"></html>' % html_lib.escape(json.dumps(rows), quote=True)
        self.assertEqual(delivery.parse_layout_dom(dom)[0]["body_font_px"], 20)
        with self.assertRaises(ValueError):
            delivery.parse_layout_dom("<html></html>")

    def test_measurement_source_is_required(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result.pop("measurement_source", None)
        path = Path(self.tmp.name) / "no-source.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "measurement_source_missing" for f in check["findings"]))

    def test_design_request_change_blocks_check(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        request_path = Path(self.tmp.name) / "projects" / self.pid / "design_request.json"
        request = json.loads(request_path.read_text(encoding="utf-8"))
        request["status"] = "tampered"
        request_path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(self._result()))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "design_request_changed" for f in check["findings"]))

    def test_pdf_check_passes_with_chinese_text(self) -> None:
        with patch("folovo.delivery._pdf_pages", return_value=["中文正文", "English"]):
            result = delivery.check_pdf(__file__, expect_pages=2)
        self.assertEqual(result["verdict"], "PASS")
        self.assertGreaterEqual(result["cjk_chars"], 4)

    def test_pdf_check_fails_on_replacement_and_empty_page(self) -> None:
        with patch("folovo.delivery._pdf_pages", return_value=["�", ""]):
            result = delivery.check_pdf(__file__, expect_pages=2)
        self.assertEqual(result["verdict"], "FAIL")
        self.assertEqual(result["replacement_chars"], 1)
        self.assertEqual(result["empty_pages"], [2])

    def test_visual_without_basis_blocks_ready(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        result = json.loads(self._result().read_text(encoding="utf-8"))
        result["pages"][0]["visual"] = {"subject": "a car"}
        path = Path(self.tmp.name) / "bad-visual.json"
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        check = delivery.check_design_result(self.pid, str(path))
        self.assertEqual(check["verdict"], "blocked")
        self.assertTrue(any(f["code"] == "visual_without_basis" for f in check["findings"]))

    def test_delivery_required_routes_simple_content_out(self) -> None:
        simple = projects.create_project(
            "一篇普通文章", seed_type="text", title="普通文章",
            project_id="p0-simple", platform="wechat", intent="article")
        self.assertFalse(delivery.delivery_required(simple["id"])["required"])
        self.assertTrue(delivery.delivery_required(self.pid)["required"])

    def _pipeline(self) -> None:
        delivery.build_coverage(self.pid)
        delivery.build_spine(self.pid)
        delivery.build_design_request(self.pid)
        check = delivery.check_design_result(self.pid, str(self._result()))
        self.assertEqual(check["verdict"], "ready")
        self.assertEqual(delivery.check_coverage(self.pid, str(self._gold()))["verdict"], "PASS")

    def test_delivery_state_write_is_atomic(self) -> None:
        target = Path(self.tmp.name) / "projects" / self.pid / "atomic.json"
        delivery._write(self.pid, "atomic.json", {"value": 1})
        self.assertEqual(1, json.loads(target.read_text(encoding="utf-8"))["value"])
        with patch("folovo.delivery.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                delivery._write(self.pid, "atomic.json", {"value": 2})
        self.assertEqual(1, json.loads(target.read_text(encoding="utf-8"))["value"])
        leftovers = list(target.parent.glob(".delivery-*"))
        self.assertEqual([], leftovers)

    @requires_shared_deck
    def test_ready_binds_snapshot_and_goes_stale_after_html_change(self) -> None:
        self._pipeline()
        ready = delivery.mark_ready(self.pid)
        self.assertTrue(ready["ok"])
        snapshot = ready["delivery"]["ready"]["snapshot"]
        for key in ("project_revision", "content_revision", "coverage", "design",
                    "html", "pdf", "required_formats"):
            self.assertIn(key, snapshot)
        self.assertTrue(snapshot["html"]["sha256"].startswith("sha256:"))
        self.assertEqual(snapshot["required_formats"], ["html"])
        html_path = Path(self.tmp.name) / "artifact.html"
        html_path.write_text("<html><body>changed after ready</body></html>", encoding="utf-8")
        state = delivery.delivery_state(self.pid)
        self.assertEqual(state["state"], "ready_stale")
        self.assertIn("html_changed", state["stale_reasons"])
        refused = delivery.record_acceptance(self.pid, True, "roy")
        self.assertFalse(refused["ok"])
        self.assertIn("not_ready:ready_stale", refused["blockers"])
        recorded = delivery.record_acceptance(
            self.pid, True, "roy", reason="用户接受修改后的版本", allow_exception=True)
        self.assertTrue(recorded["ok"])
        self.assertTrue(recorded["exception"])

    @requires_shared_deck
    def test_ready_blocks_when_content_changes_after_coverage(self) -> None:
        self._pipeline()
        rows = [{"id": fid, "statement": text} for fid, text in FACTS]
        rows.append({"id": "F009", "statement": "新增事实改变了内容版本"})
        projects.write_jsonl(self.pid, "facts.jsonl", rows)
        ready = delivery.mark_ready(self.pid)
        self.assertFalse(ready["ok"])
        self.assertTrue(any("旧内容版本" in blocker for blocker in ready["blockers"]))

    def test_acceptance_before_ready_is_an_explicit_exception(self) -> None:
        refused = delivery.record_acceptance(self.pid, True, "roy")
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["blockers"], ["not_ready:draft"])
        with self.assertRaises(ValueError):
            delivery.record_acceptance(self.pid, True, "roy", allow_exception=True)
        recorded = delivery.record_acceptance(
            self.pid, True, "roy", reason="用户直接采用草稿", allow_exception=True)
        self.assertTrue(recorded["ok"])
        self.assertTrue(recorded["exception"])
        self.assertFalse(recorded["direct"])

    @requires_shared_deck
    def test_false_ready_metrics_share_one_ledger(self) -> None:
        self._pipeline()
        delivery.mark_ready(self.pid)
        self.assertEqual(delivery.false_ready_summary()["summary"]["ready"], 1)
        delivery.record_acceptance(self.pid, True, "roy")
        summary = delivery.false_ready_summary()["summary"]
        self.assertEqual(summary["ready"], 1)
        self.assertEqual(summary["accepted"], 1)
        self.assertEqual(summary["pending"], 0)
        self.assertEqual(summary["direct_adoption_rate"], 1.0)
        self.assertEqual(summary["reviewed_error_rate"], 0.0)

    @requires_shared_deck
    def test_required_pdf_blocks_ready_when_missing(self) -> None:
        project = projects.load_project(self.pid)
        project["constraints"] = {"format": "deck", "deliverable_formats": ["pdf"]}
        projects.save_project(project)
        self._pipeline()
        ready = delivery.mark_ready(self.pid)
        self.assertFalse(ready["ok"])
        self.assertTrue(any("PDF" in blocker for blocker in ready["blockers"]))


if __name__ == "__main__":
    unittest.main()
