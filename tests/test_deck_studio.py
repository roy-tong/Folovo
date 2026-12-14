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


if __name__ == "__main__":
    unittest.main()
