from __future__ import annotations

import unittest
from unittest import mock

from folovo import deck, knowledge
from folovo.deck import audit_brief

SHARED_DECK = knowledge.shared_deck() is not None


def slide(component: str, data: dict, notes: str = "讲这一页") -> dict:
    return {"component": component, "data": data, "notes": notes}


def fact_slide(count: int) -> dict:
    return slide("evidence.fact-grid", {
        "title": "事实",
        "facts": [{"claim": f"事实 {index}"} for index in range(count)],
    })


class DeckLayoutAuditTest(unittest.TestCase):
    def test_flags_dense_fact_grid(self) -> None:
        result = audit_brief({"slides": [fact_slide(8)]})
        self.assertFalse(result["ok"])
        self.assertTrue(any(item["kind"] == "dense" for item in result["issues"]))

    def test_flags_sparse_flow(self) -> None:
        result = audit_brief({"slides": [slide("workflow.animated-flow", {
            "title": "流程", "steps": [{"title": "一"}, {"title": "二"}],
        })]})
        self.assertTrue(any(item["kind"] == "sparse" for item in result["issues"]))

    def test_flags_three_identical_components(self) -> None:
        slides = [slide("brand.hero-statement", {
            "statement": "同一句", "proof_points": [{"value": "1", "label": "条"}],
        }) for _ in range(3)]
        result = audit_brief({"slides": slides})
        self.assertTrue(any(item["kind"] == "repetition" for item in result["issues"]))

    def test_flags_missing_notes(self) -> None:
        result = audit_brief({"slides": [slide("brand.hero-statement", {
            "statement": "一句判断", "proof_points": [],
        }, notes="")]})
        self.assertTrue(any(item["kind"] == "missing-notes" for item in result["issues"]))

    def test_clean_five_page_brief_passes(self) -> None:
        slides = [
            slide("brand.hero-statement", {"statement": "判断", "proof_points": [
                {"value": "1", "label": "条"}, {"value": "2", "label": "个"}, {"value": "3", "label": "页"},
            ]}),
            fact_slide(4),
            slide("workflow.animated-flow", {"steps": [{"title": str(i)} for i in range(5)]}),
            slide("product.business-bento", {"items": [{"label": str(i)} for i in range(4)]}),
            slide("roadmap.milestone-story", {"milestones": [{"name": str(i)} for i in range(5)]}),
        ]
        result = audit_brief({"slides": slides})
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(0, result["count"])


class DeckReviewDocumentTest(unittest.TestCase):
    """brief 与宿主提交都转成同一份 `ovo.deck-review/1`，规则正本在共享层。"""

    def test_brief_pages_carry_roles_and_text_load(self) -> None:
        brief = {"id": "folovo-p-D1", "title": "标题", "slides": [
            slide("brand.hero-statement", {"eyebrow": "FOLOVO / EVIDENCE TO DECK", "statement": "判断"}),
            slide("evidence.fact-grid", {"eyebrow": "论证 01 / ARGUMENT", "title": "节", "facts": [
                {"claim": "事实一"}, {"claim": "事实二"}]}),
            slide("roadmap.milestone-story", {"eyebrow": "议程 / AGENDA", "title": "议程",
                                              "milestones": [{"name": "一"}]}),
            slide("evidence.fact-grid", {"eyebrow": "论证 02 / ARGUMENT", "title": "节二", "facts": [
                {"claim": "事实三"}]}),
            slide("brand.hero-statement", {"eyebrow": "结论 / TAKEAWAY", "statement": "收尾"}),
        ]}
        doc = deck.build_review_document(brief)
        self.assertEqual("ovo.deck-review/1", doc["schema"])
        self.assertEqual(["cover", "evidence", "agenda", "evidence", "decision"],
                         [page["role"] for page in doc["pages"]])
        self.assertGreater(doc["pages"][1]["text_chars"], doc["pages"][2]["text_chars"])
        # 自动 brief 不声明条目数，避免把章节标题里的数字误判成承诺
        self.assertTrue(all("items" not in page for page in doc["pages"]))

    def test_boundary_page_is_last_and_tagged_appendix(self) -> None:
        brief = {"id": "folovo-p-D1", "title": "标题", "slides": [
            slide("brand.hero-statement", {"eyebrow": "FOLOVO / EVIDENCE TO DECK", "statement": "判断"}),
            slide("workflow.animated-flow", {"eyebrow": "论证 / ARGUMENT", "title": "论证",
                                             "steps": [{"name": "一"}, {"name": "二"}, {"name": "三"}]}),
            slide("brand.hero-statement", {"eyebrow": "结论 / TAKEAWAY", "statement": "收尾"}),
            slide("evidence.fact-grid", {"eyebrow": "证据边界 / BOUNDARY",
                                          "title": "哪些是事实，哪些还没有验证",
                                          "facts": [{"claim": "事实一"}], "gap": "待验证"}),
        ]}
        doc = deck.build_review_document(brief)
        self.assertEqual("appendix", doc["pages"][-1]["role"])
        self.assertTrue(doc["pages"][-1].get("boundary"))
        result = deck.run_deck_review(doc)
        self.assertNotIn("boundary_too_early",
                         {item["code"] for item in result.get("findings") or []})

    def test_creative_submission_keeps_declared_contract(self) -> None:
        response = {"deck": {
            "canvas": {"width": 1600, "height": 900},
            "type_scale": {"body": 20, "title": 44},
            "anchors": [{"id": "A1", "text": "采购标准转向结果", "must_cover": True}],
            "spine": [{"section": "S1", "takeaway": "按结果采购", "pages": [1]}],
        }}
        brief = {"id": "folovo-p-D1", "title": "标题"}
        doc = deck.build_review_document(brief, response=response, slides=[
            {"title": "7 个产品资产", "html": "<h2>7 个产品资产</h2><p>只写了三个</p>",
             "items": 3, "role": "argument", "theme": "light", "covers": ["A1"],
             "claim": "七个资产各自独立验收", "notes": "讲资产"},
        ])
        self.assertEqual(3, doc["pages"][0]["items"])
        self.assertEqual(["A1"], doc["pages"][0]["covers"])
        self.assertEqual(1600, doc["canvas"]["width"])

    @unittest.skipUnless(SHARED_DECK, "ovo_content.deck not importable")
    def test_measured_theme_and_items_feed_claim_and_theme_checks(self) -> None:
        response = {"deck": {
            "canvas": {"width": 1600, "height": 900},
            "type_scale": {"body": 20, "title": 44},
            "measurements": [
                {"index": index, "theme": "light" if index % 2 else "dark",
                 "items": 3 if index == 1 else None,
                 "top": 0.1, "bottom": 0.8, "left": 0.05, "right": 0.95,
                 "body_font_px": 20, "overflow": False,
                 "regions": {"left": {"chars": 80, "body_font_px": 20, "height": 0.7},
                             "right": {"chars": 80, "body_font_px": 20, "height": 0.7}}}
                for index in range(1, 7)
            ],
        }}
        slides = [
            {"title": "7 个产品资产，各自独立验收", "html": "<h2>7 个产品资产</h2>",
             "claim": "七个资产各自独立验收", "notes": "讲资产", "role": "argument"}
        ] + [
            {"title": "第 %d 页" % index, "html": "<p>正文</p>",
             "claim": "第 %d 页的判断" % index, "notes": "讲这一页", "role": "argument"}
            for index in range(2, 7)
        ]
        doc = deck.build_review_document({"id": "p", "title": "测试"}, response=response,
                                         slides=slides)
        self.assertEqual(3, doc["pages"][0]["items"])
        self.assertEqual("light", doc["pages"][0]["theme"])
        result = deck.run_deck_review(doc)
        codes = {item["code"] for item in result.get("findings") or []}
        self.assertIn("claim_count_mismatch", codes)
        self.assertIn("theme_alternation", codes)

    @unittest.skipUnless(SHARED_DECK, "ovo_content.deck not importable")
    def test_claim_without_measured_items_is_unchecked(self) -> None:
        doc = deck.build_review_document({"id": "p", "title": "测试"}, slides=[
            {"title": "7 个产品资产", "html": "<h2>7 个产品资产</h2>",
             "claim": "七个资产各自独立验收", "notes": "讲资产", "role": "argument"},
        ])
        result = deck.run_deck_review(doc)
        self.assertEqual("UNCHECKED", result["verdict"])
        self.assertIn("claim_counts", result["unchecked"])

    @unittest.skipUnless(SHARED_DECK, "ovo_content.deck not importable")
    def test_claim_mismatch_blocks_until_acknowledged(self) -> None:
        doc = {
            "schema": "ovo.deck-review/1",
            "canvas": {"width": 1600, "height": 900},
            "pages": [{"index": 1, "role": "argument", "component": "custom",
                       "title": "7 个产品资产", "items": 3, "text_chars": 180,
                       "notes": "讲资产"}],
        }
        with self.assertRaisesRegex(ValueError, "7 个"):
            deck.enforce_deck_review(doc, {})
        acknowledged = deck.enforce_deck_review(doc, {
            "audit_acknowledgement": "七个资产里有四个在下一页展开，本页只列前三"})
        self.assertFalse(acknowledged["ok"])
        self.assertEqual("七个资产里有四个在下一页展开，本页只列前三",
                         acknowledged["acknowledgement"])

    def test_missing_shared_layer_is_unchecked_not_failed(self) -> None:
        with mock.patch.object(knowledge, "shared_deck", return_value=None):
            result = deck.run_deck_review({"schema": "ovo.deck-review/1", "pages": []})
        self.assertEqual("UNCHECKED", result["verdict"])
        self.assertIn("ovo_content.deck", result["reason"])

    def test_shared_errors_do_not_become_a_pass(self) -> None:
        broken = mock.Mock()
        broken.review.side_effect = ValueError("bad document")
        with mock.patch.object(knowledge, "shared_deck", return_value=broken):
            result = deck.run_deck_review({"schema": "ovo.deck-review/1", "pages": []})
        self.assertEqual("INDETERMINATE", result["verdict"])
        self.assertIn("bad document", result["reason"])


class CreativeShellTest(unittest.TestCase):
    """外层容器自己拥有画布；页面内容不再随视口重排。"""

    def shell(self) -> str:
        return deck._creative_shell("标题", ".hero{color:red}", [
            {"title": "封面", "html": "<h1>封面</h1>", "theme": "dark"},
            {"title": "内页", "html": "<h2>内页</h2>"},
        ], {"width": 1600, "height": 900})

    def test_stage_is_fixed_and_centered(self) -> None:
        html = self.shell()
        self.assertIn("width:1600px;height:900px", html)
        self.assertIn("translate(-50%,-50%) scale(var(--deck-zoom,1))", html)
        self.assertNotIn("min-height:100vh", html)

    def test_pages_are_paged_not_stacked(self) -> None:
        html = self.shell()
        self.assertIn('data-active', html)
        self.assertIn("ArrowRight", html)
        self.assertEqual(2, html.count('<section class="slide"'))

    def test_theme_and_overflow_are_reported(self) -> None:
        html = self.shell()
        self.assertIn('data-theme="dark"', html)
        self.assertIn("data-deck-overflow", html)

    def test_print_keeps_every_page(self) -> None:
        html = self.shell()
        self.assertIn("@media print", html)
        self.assertIn("page-break-after:always", html)


if __name__ == "__main__":
    unittest.main()


class MeasuredDeckTest(unittest.TestCase):
    """浏览器实测回填后，字号与版心才进入审查；测不到就判 UNCHECKED。"""

    def test_measurements_become_geometry_and_font(self):
        response = {"deck": {"canvas": {"width": 1600, "height": 900}, "measurements": [
            {"index": 1, "top": 0.1, "bottom": 0.9, "left": 0.05, "right": 0.95,
             "body_font_px": 13, "overflow": False},
        ]}}
        doc = deck.build_review_document({"id": "p-D1", "title": "t"},
                                         response=response,
                                         slides=[{"title": "页", "html": "<h2>页</h2>"}])
        self.assertEqual("creative", doc["mode"])
        page = doc["pages"][0]
        self.assertEqual({"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}, page["geometry"])
        self.assertEqual(13, page["body_font_px"])

    def test_overflow_measurement_is_kept(self):
        doc = deck.build_review_document({"id": "p-D1", "title": "t"}, response={
            "deck": {"measurements": [
                {"index": 1, "top": 0.1, "bottom": 0.9, "left": 0.05, "right": 0.95,
                 "body_font_px": 20, "overflow": True}]}},
            slides=[{"title": "页", "html": "<p>页</p>"}])
        self.assertTrue(doc["pages"][0]["overflow"])

    @unittest.skipUnless(SHARED_DECK, "ovo_content.deck not importable")
    def test_unchecked_review_does_not_block(self):
        doc = {
            "schema": "ovo.deck-review/1", "mode": "creative",
            "canvas": {"width": 1600, "height": 900},
            "pages": [{"index": 1, "role": "argument", "component": "custom",
                       "title": "页", "text_chars": 180, "notes": "讲"}],
        }
        review = deck.enforce_deck_review(doc, {})
        self.assertEqual("UNCHECKED", review["verdict"])
        self.assertIn("geometry", review["unchecked"])

    def test_shell_exposes_measurements(self):
        html = deck._creative_shell("标题", "", [
            {"title": "一", "html": "<p>一</p>"},
            {"title": "二", "html": "<p>二</p>"},
        ], {"width": 1600, "height": 900})
        self.assertIn("window.__deckLayout", html)
        self.assertIn("data-deck-layout", html)
        self.assertIn("body_font_px", html)
        self.assertIn("audit=1", html)


class RegionMeasurementTest(unittest.TestCase):
    def test_region_and_card_measurements_are_carried(self):
        response = {"deck": {"measurements": [{
            "index": 1, "top": 0.1, "bottom": 0.9, "left": 0.05, "right": 0.95,
            "body_font_px": 20, "overflow": False, "footer_top": 0.89,
            "card_gap": 0.65, "empty_blocks": 2, "broken_media": 1,
            "regions": {"left": {"chars": 200, "body_font_px": 20, "height": 0.8},
                        "right": {"chars": 120, "body_font_px": 12, "height": 0.3}},
        }]}}
        doc = deck.build_review_document({"id": "p-D1", "title": "t"}, response=response,
                                         slides=[{"title": "页", "html": "<p>页</p>"}])
        page = doc["pages"][0]
        self.assertEqual(12, page["regions"]["right"]["body_font_px"])
        self.assertEqual(0.65, page["card_gap"])
        self.assertEqual(2, page["empty_blocks"])
        self.assertEqual(1, page["broken_media"])
        self.assertEqual(0.89, page["footer_top"])

    def test_shell_exposes_region_and_card_measurements(self):
        html = deck._creative_shell("标题", "", [
            {"title": "一", "html": "<p>一</p>"}],
            {"width": 1600, "height": 900})
        for token in ("regions", "card_gap", "footer_top", "empty_blocks",
                      "broken_media", "medianFont"):
            self.assertIn(token, html)


class NarrativeContractTest(unittest.TestCase):
    def test_narrative_is_carried_into_the_review_document(self):
        response = {"deck": {"narrative": {
            "kind": "investor",
            "beats": [{"id": "problem", "label": "问题", "pages": [1]}],
        }}}
        doc = deck.build_review_document({"id": "p-D1", "title": "t"}, response=response,
                                         slides=[{"title": "问题", "html": "<p>问题</p>"}])
        self.assertEqual("investor", doc["narrative"]["kind"])
        self.assertEqual([1], doc["narrative"]["beats"][0]["pages"])


class PageContractTest(unittest.TestCase):
    """页标、文字块、数字口径从测量一路带进审查文档，不在中途丢掉。"""

    def test_measured_label_and_blocks_survive_into_the_review(self):
        response = {"deck": {"canvas": {"width": 1600, "height": 900},
                             "type_scale": {"body": 20, "title": 44},
                             "measurements": [{
                                 "index": 1, "label": "07", "top": 0.1, "bottom": 0.9,
                                 "left": 0.05, "right": 0.95, "body_font_px": 20,
                                 "overflow": False,
                                 "blocks": [
                                     {"role": "text", "text": "左侧正文", "font": 20,
                                      "rect": {"x": 0.05, "y": 0.60, "w": 0.40, "h": 0.12}},
                                     {"role": "text", "text": "叠上来的说明", "font": 20,
                                      "rect": {"x": 0.05, "y": 0.64, "w": 0.40, "h": 0.10}},
                                 ]}]}}
        doc = deck.build_review_document(
            {"id": "p-D1", "title": "t"}, response=response,
            slides=[{"title": "页", "html": "<p>页</p>", "role": "argument",
                     "claim": "这一页的判断", "notes": "讲这一页"}])
        page = doc["pages"][0]
        self.assertEqual("07", page["label"])
        self.assertEqual(2, len(page["blocks"]))
        result = deck.run_deck_review(doc)
        collision = [row for row in result["findings"] if row["code"] == "text_collision"]
        self.assertTrue(collision, result["findings"])
        self.assertEqual("07", collision[0]["page_label"])

    def test_brief_page_metrics_come_from_the_fact_ledger(self):
        brief = {"id": "p-D1", "title": "t", "slides": [
            {"component": "evidence.fact-grid", "notes": "讲",
             "data": {"eyebrow": "论证 01 / ARGUMENT", "title": "节",
                      "facts": [{"claim": "Agent 调用 5000 万次",
                                 "metric": "Agent 发起的调用", "value": 5000,
                                 "unit": "万次", "scope": "Upwork MCP，2026 年累计",
                                 "source": "Upwork 财报"}]}},
        ]}
        doc = deck.build_review_document(brief)
        metric = doc["pages"][0]["metrics"][0]
        self.assertEqual("5000", metric["value"])
        self.assertEqual("Agent 发起的调用", metric["label"])
        self.assertEqual("Upwork MCP，2026 年累计", metric["scope"])

    def test_shell_emits_page_label_and_text_blocks(self):
        html = deck._creative_shell("标题", "", [{"title": "一", "html": "<p>一</p>"}],
                                    {"width": 1600, "height": 900})
        self.assertIn("data-page-label", html)
        self.assertIn("textBlocks", html)
        self.assertIn("chromeBlocks", html)
        self.assertIn("blocks:pageBlocks", html)


class AuditWaiverTest(unittest.TestCase):
    """放行要逐条点名：同一条 error 有稳定 ID，豁免必须写理由。"""

    def doc(self):
        return {"schema": "ovo.deck-review/1",
                "canvas": {"width": 1600, "height": 900},
                "pages": [{"index": 1, "role": "argument", "component": "custom",
                           "title": "7 个产品资产", "items": 3, "text_chars": 180,
                           "notes": "讲资产"}]}

    def test_an_unrelated_waiver_does_not_clear_the_error(self):
        with self.assertRaisesRegex(ValueError, "audit_waivers"):
            deck.enforce_deck_review(self.doc(), {
                "audit_waivers": [{"id": "different@deck#00000000", "reason": "别的页"}]})

    def test_waiving_each_error_records_the_reason(self):
        findings = deck.run_deck_review(self.doc())["findings"]
        errors = [row for row in findings if row["severity"] == "error"]
        self.assertTrue(errors)
        reviewed = deck.enforce_deck_review(self.doc(), {
            "audit_waivers": [{"id": row["id"], "reason": "下一版拆成两页"} for row in errors]})
        self.assertEqual(0, reviewed["discharge"]["counts"]["outstanding"])
        self.assertEqual("all_waived", reviewed["waiver_mode"])
        self.assertEqual("下一版拆成两页", reviewed["discharge"]["waived"][0]["reason"])


class SlotBudgetTest(unittest.TestCase):
    def test_a_long_title_is_reported_as_over_budget(self):
        brief = {"slides": [{
            "component": "brand.hero-statement", "notes": "讲",
            "data": {"statement": "把" + "复杂交付" * 8 + "写成一句标题"},
        }]}
        issues = audit_brief(brief)["issues"]
        self.assertTrue([row for row in issues
                         if row["kind"] == "slot_over_budget" and row["slot"] == "title"],
                        issues)
