"""Tests for Folovo Deck Studio CLI, MCP, and built-in Studio renderer upgrade."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from folovo import cli, deck_studio, design, mcp


class FolovoDeckStudioTest(unittest.TestCase):
    def test_catalog_and_recommend_design(self):
        cat = deck_studio.studio_catalog()
        self.assertGreaterEqual(len(cat["themes"]), 36)
        self.assertEqual(len(cat["layouts"]), 13)
        self.assertGreaterEqual(len(cat["icons"]), 30)

        rec = design.recommend_design(industry="新消费时尚品牌", purpose="gtm_sales")
        self.assertIn(rec["theme"], ("emerald-coral", "matcha-coral", "cartier-obsidian"))
        self.assertEqual(rec["rhythm"], "unified")
        self.assertEqual(rec["hero_theme"], rec["content_theme"])

        auto_rec = design.recommend_design(industry="新能源汽车 SUV 销量复盘", purpose="investor_bp")
        self.assertEqual(auto_rec["theme"], "midnight-champagne")

    def test_compose_deck_cli_and_mcp(self):
        spec = {
            "schema": "ovo.deck-studio/1",
            "title": "Folovo 视觉升级实测",
            "brand": "FOLOVO",
            "industry": "AI Agent 基础设施",
            "purpose": "investor_bp",
            "slides": [
                {
                    "layout": "hero_bento",
                    "title": "智能充足，独立核验仍然稀缺",
                    "highlight": "独立核验",
                    "lead": "用 16 套跨界配色与 12 种多模态版式构建高信息密度 Deck。",
                    "kpis": [
                        {"value": "16 套", "label": "2026 时尚与专业配色"},
                        {"value": "12 种", "label": "防空洞多模态版式"},
                    ],
                },
                {
                    "layout": "table_chart",
                    "title": "重构前后信息密度与留白均衡对照",
                    "table": {
                        "headers": ["维度", "Studio 新版", "旧版平铺卡片"],
                        "highlight_col": 1,
                        "rows": [["卡片底部空洞", "< 15%", "55%–62%"], ["视觉形态", "图标+SVG+表", "纯文字框"]],
                    },
                    "visual": {
                        "kind": "horizontal_bars",
                        "groups": [{"title": "卡片底部无效留白（越低越好）", "bars": [
                            {"label": "Studio 新版", "value": 12, "display": "12%", "highlight": True},
                            {"label": "旧版卡片", "value": 58, "display": "58%"},
                        ]}],
                    },
                    "callout": {"badge": "核心收益", "text": "单页可扫读性提升且消除半空卡片缺陷"},
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            out_dir = Path(tmp) / "out"

            # Direct Python API
            res = deck_studio.compose_deck(spec_path, out_dir=out_dir)
            self.assertTrue(res["ok"])
            self.assertEqual(res["slides"], 2)
            self.assertTrue(Path(res["html"]).is_file())

            # CLI path
            parser = cli.build_parser()
            args = parser.parse_args(["deck", "--studio", str(spec_path), "--out", str(Path(tmp) / "cli_out"), "--json"])
            rc = cli.cmd_deck(args)
            self.assertEqual(rc, 0)
            self.assertTrue((Path(tmp) / "cli_out" / "deck.html").is_file())

            # MCP path (stays within 12-tool surface)
            tools = mcp.TOOLS
            self.assertEqual(len(tools), 12)
            mcp_cat = mcp._call_tool("folovo_export", {"format": "studio_catalog"})
            self.assertFalse(mcp_cat.get("isError"))
            mcp_res = mcp._call_tool("folovo_export", {
                "format": "studio",
                "studio_spec": spec,
                "out": str(Path(tmp) / "mcp_out"),
            })
            self.assertFalse(mcp_res.get("isError"))
            self.assertTrue((Path(tmp) / "mcp_out" / "deck.html").is_file())

    def test_three_stage_art_director_via_design_api(self):
        cat = deck_studio.studio_catalog()
        self.assertGreaterEqual(len(cat.get("styles") or []), 6)
        self.assertGreaterEqual(len(cat.get("routes") or []), 8)
        plan = design.direct_deck({
            "title": "Verovo AI 支出审计 BP",
            "industry": "AI 财务审计",
            "purpose": "investor_bp",
            "slides": [
                {"layout": "hero_split", "title": "收据即事实"},
                {"layout": "split_media", "title": "核验引擎", "visual": {"kind": "receipt_audit"}},
                {"layout": "closing_cta", "title": "下一步"},
            ],
        })
        self.assertEqual(plan["stage_1_style"]["style"], "quiet-luxury-editorial")
        self.assertEqual(plan["stage_2_palette"]["theme"], "pine-amber")
        self.assertEqual(len(plan["stage_3_page_routes"]), 3)

    def test_interactive_studio_deck_and_media_binding_verification(self):
        import hashlib
        from folovo import visual_eval

        cat = deck_studio.studio_catalog()
        self.assertEqual(
            ["before_after_slider", "scenario_morph", "param_simulator", "frame_scrubber"],
            cat.get("interactive_widgets"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame = root / "frame0.png"
            frame.write_bytes(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01"
                b"\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            real_sha = "sha256:" + hashlib.sha256(frame.read_bytes()).hexdigest()
            binding = {
                "schema": "ovo.media-binding/1",
                "binding_id": "mb-folovo-1",
                "project_id": "proj-f",
                "assets": [{"asset_id": "A1", "ref": "frame0.png", "kind": "image", "sha256": real_sha}],
                "bindings": [{"asset_id": "A1", "target_kind": "slide", "target_id": "02"}],
            }
            mb_path = root / "binding.json"
            mb_path.write_text(json.dumps(binding, ensure_ascii=False), encoding="utf-8")

            spec = {
                "title": "Folovo 交互式演示实测",
                "brand": "FOLOVO",
                "slides": [
                    {
                        "label": "01",
                        "title": "参数沙盘测试",
                        "notes": "演示现场调参",
                        "interactive": {
                            "kind": "param_simulator",
                            "controls": [{"id": "n", "label": "Agent 数量", "min": 1, "max": 20, "step": 1, "value": 5}],
                            "outputs": [{"id": "cost", "label": "总成本", "expr": "n * 12", "prefix": "$", "decimals": 0}],
                        },
                    },
                    {
                        "label": "02",
                        "title": "对照测试",
                        "interactive": {
                            "kind": "before_after_slider",
                            "before": {"label": "旧版", "src": "frame0.png"},
                            "after": {"label": "新版", "src": "frame0.png"},
                        },
                    },
                ],
            }
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            res = deck_studio.compose_deck(spec_path, out_dir=root / "out", media_binding=mb_path)
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["interactive"]["enabled"])
            self.assertEqual(2, res["interactive"]["widget_count"])
            self.assertEqual("PASS", res["media_binding"]["verdict"])

            # visual_eval recognizes interactive slides as non-empty
            ad_eval = visual_eval.evaluate_art_direction(spec)
            self.assertFalse(any(f["id"] == "empty_slide" for f in ad_eval["findings"]))

            # Tampered local media file fails closed when media_binding is supplied
            frame.write_bytes(b"corrupted-bytes")
            bad = deck_studio.compose_deck(spec_path, out_dir=root / "out_bad", media_binding=mb_path)
            self.assertFalse(bad["ok"])
            self.assertEqual("FAIL", bad["media_binding"]["verdict"])

    def test_bound_media_uses_verified_bytes_and_preserves_last_good_deck(self):
        import base64
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            approved = root / "approved.png"
            old = root / "old.png"
            approved.write_bytes(b"approved-image-bytes")
            old.write_bytes(b"old-image-bytes")
            binding = {
                "schema": "ovo.media-binding/1", "binding_id": "mb-revision", "project_id": "p",
                "assets": [{"asset_id": "A1", "ref": "approved.png", "kind": "image",
                            "sha256": "sha256:" + hashlib.sha256(approved.read_bytes()).hexdigest()}],
                "bindings": [{"asset_id": "A1", "target_kind": "slide", "target_id": "02", "role": "after"}],
            }

            def spec(side):
                return {"title": "Media revision", "slides": [
                    {"label": "01", "title": "Cover"},
                    {"label": "02", "title": "Compare", "interactive": {
                        "kind": "before_after_slider", "before": dict(side), "after": dict(side)}},
                ]}

            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec({"asset_id": "A1"})), encoding="utf-8")
            out = root / "out"
            good = deck_studio.compose_deck(spec_path, out_dir=out, media_binding=binding)
            self.assertTrue(good["ok"], good)
            self.assertIn(base64.b64encode(b"approved-image-bytes").decode(), Path(good["html"]).read_text())

            official = out / "deck.html"
            official.write_text("last good", encoding="utf-8")
            spec_path.write_text(json.dumps(spec({"src": "old.png"})), encoding="utf-8")
            stale = deck_studio.compose_deck(spec_path, out_dir=out, media_binding=binding)
            self.assertFalse(stale["ok"])
            self.assertEqual("last good", official.read_text(encoding="utf-8"))
            self.assertTrue(Path(stale["preview_html"]).is_file())

            approved.unlink()
            for document in (spec_path, spec({"src": "approved.png"})):
                official.write_text("last good", encoding="utf-8")
                failed = deck_studio.compose_deck(document, out_dir=out, media_binding=binding)
                self.assertFalse(failed["ok"])
                self.assertEqual("last good", official.read_text(encoding="utf-8"))

    def test_bound_before_after_roles_cannot_be_swapped(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, payload in (("before.png", b"before"), ("after.png", b"after")):
                (root / name).write_bytes(payload)
            binding = {
                "schema": "ovo.media-binding/1", "binding_id": "mb-roles", "project_id": "p",
                "assets": [{"asset_id": name.split(".")[0].upper(), "ref": name, "kind": "image",
                            "sha256": "sha256:" + hashlib.sha256((root / name).read_bytes()).hexdigest()}
                           for name in ("before.png", "after.png")],
                "bindings": [
                    {"asset_id": "BEFORE", "target_kind": "slide", "target_id": "02", "role": "before"},
                    {"asset_id": "AFTER", "target_kind": "slide", "target_id": "02", "role": "after"},
                ],
            }

            def document(before, after):
                return {"title": "Roles", "slides": [
                    {"label": "01", "title": "Cover"},
                    {"label": "02", "title": "Compare", "interactive": {
                        "kind": "before_after_slider", "before": before, "after": after}},
                ]}

            path = root / "spec.json"
            path.write_text(json.dumps(document({"asset_id": "BEFORE"}, {"asset_id": "AFTER"})), encoding="utf-8")
            good = deck_studio.compose_deck(path, out_dir=root / "out", media_binding=binding)
            self.assertTrue(good["ok"], good)
            path.write_text(json.dumps(document({"src": "after.png"}, {"src": "before.png"})), encoding="utf-8")
            swapped = deck_studio.compose_deck(path, out_dir=root / "out", media_binding=binding)
            self.assertFalse(swapped["ok"])
            self.assertIn("RENDERED_MEDIA_MISMATCH", json.dumps(swapped["media_binding"]["errors"]))

    def test_fashion_directions_cli_and_mcp_with_style_and_frameless(self):
        proposal = design.propose_directions({"title": "高定展陈提案"})
        self.assertEqual(len(proposal["directions"]), 3)
        self.assertEqual(
            {d["theme"] for d in proposal["directions"]},
            {"gallery-monolith", "runway-monochrome", "maison-oxblood"},
        )

        # CLI --studio-directions
        parser = cli.build_parser()
        args = parser.parse_args(["deck", "--studio-directions", "--json"])
        self.assertEqual(cli.cmd_deck(args), 0)

        # MCP studio_directions & style/frameless passthrough (still 12 tools)
        self.assertEqual(len(mcp.TOOLS), 12)
        mcp_dir = mcp._call_tool("folovo_export", {"format": "studio_directions"})
        self.assertFalse(mcp_dir.get("isError"))

        spec = {
            "title": "先锋展陈实测",
            "brand": "ATELIER",
            "slides": [
                {"label": "01", "title": "先锋展陈开篇", "kpis": [{"value": "0px", "label": "建筑锐角"}]},
                {"label": "02", "title": "无框参数沙盘", "interactive": {
                    "kind": "param_simulator",
                    "controls": [{"id": "x", "label": "基数", "min": 1, "max": 10, "step": 1, "value": 4}],
                    "outputs": [{"id": "y", "label": "产出", "expr": "x * 5", "decimals": 0}],
                }, "cards": [{"kicker": "[01]", "title": "无框呈现", "desc": "融入建筑网格"}]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            res = deck_studio.compose_deck(
                spec,
                out_dir=Path(tmp) / "out",
                style="avant-garde-exhibition",
                theme="runway-monochrome",
                frameless=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["design_direction"]["style"], "avant-garde-exhibition")
            self.assertEqual(res["design_direction"]["theme"], "runway-monochrome")
            self.assertTrue(res["design_direction"]["frameless"])
            html = Path(res["html"]).read_text(encoding="utf-8")
            self.assertIn('data-border-mode="deconstructed-index"', html)
            self.assertIn('data-frameless="1"', html)

    def test_learned_preferences_and_domain_adaptive_fashion_directions(self):
        from folovo import preference_learning

        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "prefs"
            preference_learning.record_edit_feedback(
                store,
                kind="taste",
                before={"theme": "pine-amber", "style": "quiet-luxury-editorial"},
                after={"theme": "bordeaux-lv", "style": "architectural-monograph"},
                decision="edited",
                reason="不要松针绿，改用波尔多复古高定色",
            )
            preference_learning.synthesize_profile(store)
            learned = design.load_learned_taste_preferences(store)
            self.assertIsNotNone(learned)

            plan = design.direct_deck(
                {"title": "年度商业计划 BP", "industry": "商业", "slides": [{"title": "概览"}]},
                store_dir=store,
            )
            self.assertEqual(plan["stage_2_palette"]["theme"], "bordeaux-lv")

            # CLI --studio-directions --topic dynamically surfaces domain fashion palettes
            dtc = deck_studio.propose_directions({"title": "全球金融科技跨境战略与卡地亚旗舰"}, store_dir=store)
            themes = {d["theme"] for d in dtc["directions"]}
            self.assertTrue({"prussian-shinbashi", "bordeaux-lv"} & themes)
            self.assertIn("cartier-obsidian", themes)

            # infer_task_type recognizes fashion/monograph/exhibition topics
            self.assertEqual(design.infer_task_type({"title": "安藤忠雄建筑画册展陈"}), "monograph")
            self.assertEqual(design.infer_task_type({"title": "Margiela 先锋时装走秀方案"}), "exhibition")
            self.assertEqual(design.resolve_default_theme({"title": "安藤忠雄建筑画册展陈"}), "gallery-monolith")

    def test_new_scenario_routes_visual_eval_and_pptx_parity(self):
        from folovo import visual_eval

        spec = {
            "title": "瑞士模块化出版全场景实测",
            "brand": "FOLOVO PRESS",
            "style": "swiss-modular-press",
            "theme": "prussian-shinbashi",
            "slides": [
                {"label": "01", "role": "agenda", "title": "全篇目录", "chapters": [
                    {"title": "一、背景", "desc": "市场格局", "page": "P.02"},
                    {"title": "二、里程碑", "desc": "核心指标", "page": "P.03"},
                ]},
                {"label": "02", "role": "milestone", "title": "14天自然采用验证刚需", "lead": "零买量增长。",
                 "kpis": [{"value": "314★", "label": "Stars", "sub": "14天"}],
                 "cards": [{"kicker": "PR", "metric": "17", "title": "上游合并", "desc": "真实采纳"}]},
                {"label": "03", "title": "无框扫幕对比", "lead": "编辑部双栏说明。",
                 "interactive": {"kind": "before_after_slider", "before": {"label": "旧"}, "after": {"label": "新"}},
                 "cards": [{"title": "要点一", "desc": "说明一"}, {"title": "要点二", "desc": "说明二"}]},
                {"label": "04", "title": "路线图", "milestones": [
                    {"phase": "Q1", "title": "基础", "desc": "引擎", "status": "done"},
                    {"phase": "Q2", "title": "扩张", "desc": "交付", "status": "active"},
                    {"phase": "Q3", "title": "商业化", "desc": "留存", "status": "next"},
                ]},
                {"label": "05", "title": "收官与边界", "boundary": "需人工目检。"},
            ],
        }
        ad_eval = visual_eval.evaluate_art_direction(spec)
        fids = {f["id"] for f in ad_eval["findings"]}
        self.assertNotIn("sparse_slide", fids)
        self.assertNotIn("empty_slide", fids)
        self.assertNotIn("interactive_stage_crowding", fids)

        with tempfile.TemporaryDirectory() as tmp:
            has_pptx = True
            try:
                import pptx as _pptx  # noqa: F401
            except ImportError:
                has_pptx = False
            res = deck_studio.compose_deck(spec, out_dir=Path(tmp) / "out", pptx=has_pptx)
            self.assertTrue(res["ok"])
            if has_pptx:
                raw_pptx = res.get("pptx")
                pptx_path = raw_pptx["pptx"] if isinstance(raw_pptx, dict) else raw_pptx
                self.assertTrue(pptx_path and Path(pptx_path).is_file())
                pptx_eval = visual_eval.evaluate_pptx_artifact(
                    pptx_path,
                    expected_slide_count=len(spec["slides"]),
                    expected_titles=[s["title"] for s in spec["slides"]],
                )
                self.assertIn(pptx_eval["verdict"], ("PASS", "PASS_WITH_GAP"), pptx_eval)


if __name__ == "__main__":
    unittest.main()
