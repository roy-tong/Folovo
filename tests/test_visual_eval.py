"""Tests for FOL-03: visual creation real evaluation (Art Director + HTML + real PPTX OOXML)."""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from folovo import deck_studio, visual_eval as ve

_HAS_PPTX = bool(importlib.util.find_spec("pptx"))

_STUDIO_SPEC = {
    "schema": "ovo.deck-studio/1",
    "title": "Folovo 视觉评测真实样本",
    "brand": "FOLOVO",
    "industry": "AI 财务审计",
    "purpose": "investor_bp",
    "slides": [
        {
            "layout": "hero_split",
            "title": "收据即事实，核验即护城",
            "lead": "用统一色调体系与可编辑 PPTX 交付机构级演示稿。",
            "kpis": [
                {"value": "3 阶段", "label": "艺术指导链"},
                {"value": "100%", "label": "原生可编辑文本"},
            ],
        },
        {
            "layout": "table_chart",
            "title": "重构前后信息密度与可编辑性对比",
            "table": {
                "headers": ["维度", "Studio 新版", "纯截图方案"],
                "highlight_col": 1,
                "rows": [
                    ["PPTX 文本编辑", "原生形状可改", "图片不可编辑"],
                    ["色调一致性", "单一统一主色", "多主题割裂"],
                ],
            },
            "callout": {"badge": "核验结论", "text": "交付物同时保留视觉质感与二次编辑能力"},
        },
        {
            "layout": "closing_cta",
            "title": "下一步交付与验收安排",
            "cards": [
                {"kicker": "01", "title": "自动结构评测", "desc": "检查字号、空页与标题一致率"},
                {"kicker": "02", "title": "人工视觉抽检", "desc": "由具名审核人确认审美与排版"},
            ],
            "boundary": "机械评测覆盖结构与可编辑性；审美与事实终审仍由人工完成。",
        },
    ],
}


def _write_ooxml_pptx(path: Path, slide_xmls: list[str]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        for idx, xml in enumerate(slide_xmls, start=1):
            zf.writestr(f"ppt/slides/slide{idx}.xml", xml)
    return path


def _slide_xml(texts: list[tuple[str, int]], *, pictures: int = 0) -> str:
    sp_parts = []
    for text, sz_hundredths in texts:
        sp_parts.append(
            f"<p:sp><p:txBody><a:p><a:r><a:rPr sz='{sz_hundredths}'/><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>"
        )
    pic_parts = ["<p:pic><p:blipFill/></p:pic>" for _ in range(pictures)]
    return (
        "<p:sld xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main' "
        "xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main'>"
        "<p:cSld><p:spTree>" + "".join(sp_parts + pic_parts) + "</p:spTree></p:cSld></p:sld>"
    )


class VisualEvalTest(unittest.TestCase):
    def test_evaluate_art_direction_coherent_and_defects(self) -> None:
        good = ve.evaluate_art_direction(_STUDIO_SPEC)
        self.assertEqual("folovo.visual-eval/1", good["schema"])
        self.assertEqual("PASS", good["verdict"], good)
        self.assertEqual("quiet-luxury-editorial", good["style"])
        self.assertEqual("pine-amber", good["palette"])
        self.assertEqual(3, good["slide_count"])
        self.assertGreaterEqual(good["unique_routes"], 2)

        # Empty slide + multi-theme drift + zero route diversity -> FAIL
        bad_plan = {
            "stage_1_style": {"style": "quiet-luxury-editorial"},
            "stage_2_palette": {"theme": "pine-amber", "polarity": "light"},
            "hero_theme": "pine-amber",
            "content_theme": "acid-noir",
            "stage_3_page_routes": [
                {"page": 1, "route": "big_stat_canvas", "polarity": "light"},
                {"page": 2, "route": "big_stat_canvas", "polarity": "light"},
                {"page": 3, "route": "big_stat_canvas", "polarity": "light"},
            ],
            "slides": [
                {"title": "第一页", "lead": "正常内容"},
                {},
                {"title": "第三页", "lead": "正常内容"},
            ],
        }
        bad = ve.evaluate_art_direction(bad_plan)
        self.assertEqual("FAIL", bad["verdict"])
        ids = {f["id"] for f in bad["findings"]}
        self.assertIn("empty_slide", ids)
        self.assertIn("multi_theme_drift", ids)
        self.assertIn("zero_route_diversity", ids)
        self.assertIn("adjacent_route_repetition", ids)

    def test_evaluate_pptx_artifact_catches_flattened_small_font_overflow_and_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Clean editable PPTX matching expected titles
            clean_pptx = _write_ooxml_pptx(root / "clean.pptx", [
                _slide_xml([("收据即事实", 2400), ("统一色调与原生形状", 1400)]),
                _slide_xml([("重构前后对比", 2200), ("支持二次编辑与结构核验", 1200)], pictures=1),
            ])
            res_ok = ve.evaluate_pptx_artifact(
                clean_pptx,
                expected_slide_count=2,
                expected_titles=["收据即事实", "重构前后对比"],
            )
            self.assertEqual("PASS", res_ok["verdict"], res_ok)
            self.assertEqual(1.0, res_ok["non_image_flattened_ratio"])
            self.assertEqual(1.0, res_ok["title_parity_ratio"])
            self.assertEqual(2, res_ok["editable_slide_count"])

            # Defective PPTX: slide 1 image-flattened, slide 2 blank, slide 3 small font + overflow + wrong title
            bad_pptx = _write_ooxml_pptx(root / "bad.pptx", [
                _slide_xml([], pictures=1),
                _slide_xml([], pictures=0),
                _slide_xml([("错误标题", 850), ("超长正文" * 200, 900)]),
            ])
            res_bad = ve.evaluate_pptx_artifact(
                bad_pptx,
                expected_slide_count=3,
                expected_titles=["封面标题", "第二页", "正确标题"],
            )
            self.assertEqual("FAIL", res_bad["verdict"])
            ids = {f["id"] for f in res_bad["findings"]}
            self.assertIn("image_flattened_slide", ids)
            self.assertIn("empty_pptx_slide", ids)
            self.assertIn("small_font_size", ids)
            self.assertIn("text_overflow_risk", ids)
            self.assertIn("title_parity_mismatch", ids)
            self.assertLess(res_bad["non_image_flattened_ratio"], 0.5)

    def test_end_to_end_studio_deck_and_pptx_visual_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "studio_out"
            composed = deck_studio.compose_deck(_STUDIO_SPEC, out_dir=out_dir, pptx=_HAS_PPTX)
            self.assertTrue(composed["ok"])
            html_path = Path(composed["html"])
            self.assertTrue(html_path.is_file())

            if _HAS_PPTX:
                pptx_path = Path(composed["pptx"]["pptx"])
                self.assertTrue(pptx_path.is_file())
            else:
                pptx_path = _write_ooxml_pptx(out_dir / "deck.pptx", [
                    _slide_xml([(s["title"], 2400), ("核心数据与说明文字", 1400)])
                    for s in _STUDIO_SPEC["slides"]
                ])

            report = ve.evaluate_studio_delivery(
                html_path=html_path,
                pptx_path=pptx_path,
                deck_spec=_STUDIO_SPEC,
                run_html_audit=False,
            )
            self.assertEqual("folovo.visual-eval/1", report["schema"])
            self.assertEqual("PASS", report["art_direction"]["verdict"])
            self.assertEqual(3, report["pptx_eval"]["slide_count"])
            self.assertEqual(1.0, report["pptx_eval"]["non_image_flattened_ratio"])
            self.assertEqual(1.0, report["pptx_eval"]["title_parity_ratio"])
            self.assertIn(report["pptx_eval"]["verdict"], ("PASS", "PASS_WITH_GAP"))

            # CLI verification (without HTML audit so it runs offline/fast)
            spec_file = out_dir / "spec.json"
            spec_file.write_text(__import__("json").dumps(_STUDIO_SPEC, ensure_ascii=False), encoding="utf-8")
            rc = ve.main(["--spec", str(spec_file), "--pptx", str(pptx_path)])
            self.assertEqual(0, rc)

    def test_stage_keynote_guardrails_catch_simulation_lab_and_crowding(self) -> None:
        # 1) Pure automated keynote_motion sequence passes cleanly with zero errors/warnings
        clean_keynote = {
            "title": "产品发布会 Keynote",
            "purpose": "keynote",
            "slides": [
                {
                    "layout": "keynote_motion",
                    "title": "自动全景巡航",
                    "interactive": {"kind": "frame_scrubber", "mode": "panorama", "src": "pano.jpg", "autoplay": True, "minimal": True},
                },
                {
                    "layout": "keynote_motion",
                    "title": "自动激光扫幕",
                    "interactive": {"kind": "before_after_slider", "autoplay": True, "minimal": True},
                },
                {
                    "layout": "keynote_motion",
                    "title": "零滑块场景演进",
                    "interactive": {"kind": "scenario_morph", "autoplay": True, "scenarios": [{"label": "A", "metrics": []}]},
                },
            ],
        }
        ok_rep = ve.evaluate_art_direction(clean_keynote)
        self.assertEqual("PASS", ok_rep["verdict"], ok_rep["findings"])

        # 2) Multi-slider simulation lab + crowded cards + manual controls trigger stage warnings
        cluttered = {
            "title": "产品路演",
            "purpose": "keynote",
            "slides": [
                {
                    "title": "满屏滑块仿真页",
                    "interactive": {
                        "kind": "param_simulator",
                        "controls": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
                        "outputs": [{"id": "out", "expr": "a+b+c"}],
                    },
                },
                {
                    "title": "卡片挤占动效页",
                    "interactive": {"kind": "before_after_slider", "autoplay": False, "minimal": False},
                    "cards": [{"title": "C1"}, {"title": "C2"}],
                },
            ],
        }
        warn_rep = ve.evaluate_art_direction(cluttered)
        ids = {f["id"] for f in warn_rep["findings"]}
        self.assertIn("simulation_lab_on_stage", ids)
        self.assertIn("interactive_stage_crowding", ids)
        self.assertIn("manual_controls_on_stage", ids)

        # 3) Explicit qa_sandbox mode permits multi-slider param_simulator without simulation_lab_on_stage
        sandbox_spec = dict(cluttered, delivery_mode="qa_sandbox", slides=[cluttered["slides"][0]])
        sb_rep = ve.evaluate_art_direction(sandbox_spec)
        self.assertNotIn("simulation_lab_on_stage", {f["id"] for f in sb_rep["findings"]})


if __name__ == "__main__":
    unittest.main()
