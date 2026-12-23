"""End-to-end tests verifying editorial DNA is wired across Folovo's core chain."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from folovo import design, generate, host_context, intake, projects, review


class EditorialPolicyIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def test_host_context_prompt_pack_design_and_review_enforce_editorial_dna(self):
        project = projects.create_project(
            "对外 GTM 商务 Deck 润色与重构",
            seed_type="article",
            intent="polish",
            platform="wechat",
            audience="外部影视与大模型客户",
        )
        pid = project["id"]
        intake.apply_defaults(pid)
        intake.confirm_task(pid)

        # 1. Host context accepts first-class executive & confidentiality constraints.
        updated = host_context.apply_to_project(pid, {
            "schema": host_context.SCHEMA,
            "operations": [
                {"op": "replace", "path": "/constraints/risk_posture", "value": "constructive"},
                {"op": "replace", "path": "/constraints/verbosity", "value": "executive_concise"},
                {"op": "replace", "path": "/constraints/disclosure_level", "value": "external_pre_nda"},
                {"op": "replace", "path": "/constraints/redline", "value": ["XIMEA", "BOM"]},
                {"op": "replace", "path": "/constraints/visual_assets", "value": ["stereo_frame.png"]},
            ],
        })
        self.assertEqual("external_pre_nda", updated["constraints"]["disclosure_level"])
        self.assertEqual(["XIMEA", "BOM"], updated["constraints"]["redline"])

        # 2. Prompt pack injects constructive risk, plain brevity, Pre-NDA redline & visual assets.
        pack = generate.prompt_pack(pid, "draft")
        self.assertIn("少说风险", pack["system"])
        self.assertIn("Pre-NDA", pack["system"])
        self.assertIn("XIMEA", pack["system"])
        self.assertEqual("external_pre_nda", pack["editorial_profile"]["disclosure_level"])
        user_payload = json.loads(pack["user"])
        self.assertEqual(["stereo_frame.png"], user_payload["constraints"]["visual_assets"])

        # 3. Design plan carries expression rules automatically.
        dplan = design.plan_for_project(updated, format_name="html-deck")
        self.assertEqual(1, dplan["expression_rules"]["risk_pages_max"])
        self.assertEqual("external_pre_nda", dplan["expression_rules"]["disclosure_level"])
        self.assertTrue(dplan["expression_rules"]["single_caliber_metrics"])

        # 4. Review blocks redline leak & multi-section risk pile-up directly on draft.
        bad_md = (
            "# 对外产品介绍\n\n"
            "## 产品方案\n\n采用 XIMEA 模组采集，当前 BOM 需保密。\n\n"
            "## 四线独立止损门\n\n跑不通就停。\n\n"
            "## 关键风险披露\n\n列出全部风险。\n"
        )
        generate.apply_response(pid, "draft", {
            "markdown": bad_md,
            "host_context_revision": updated["host_context_revision"],
            "prompt_sha256": pack["prompt_sha256"],
            "writing_engine": pack["writing_engine"],
        })
        bad_review = review.review_draft(pid, "D1")
        self.assertEqual("FAIL", bad_review["verdict"])
        msg_blob = json.dumps(bad_review["issues"], ensure_ascii=False)
        self.assertIn("redline_leak", msg_blob)
        self.assertIn("risk_section_overuse", msg_blob)

        # 5. Clean concise black-box draft passes cleanly.
        clean_md = (
            "# 真人微表情实拍与标准管线交付\n\n"
            "## 产品价值\n\n"
            "片场实拍零丢帧，直接导出主流动画工程文件，减少后期逐帧修图工时。\n\n"
            "## 试点与支持\n\n"
            "先签双向保密协议，两周内完成单镜头盲测验证；常规部署由我方负责，客户只需提供测试角色与对接人。\n"
        )
        generate.apply_response(pid, "draft", {
            "markdown": clean_md,
            "host_context_revision": updated["host_context_revision"],
            "prompt_sha256": pack["prompt_sha256"],
            "writing_engine": pack["writing_engine"],
        })
        good_review = review.review_draft(pid, "D1")
        self.assertEqual("PASS", good_review["verdict"], good_review["issues"])

    def test_learned_voice_rules_reach_draft_and_platform_prompt_packs(self):
        project = projects.create_project("写作偏好测试", seed_type="article", intent="polish")
        intake.apply_defaults(project["id"])
        intake.confirm_task(project["id"])
        with mock.patch("folovo.preference_learning.load_learned_voice_prompt",
                        return_value="用户已学习禁词/避讳表达（禁止使用）：临时样机编号甲"):
            for stage in ("draft", "platform_adapt"):
                pack = generate.prompt_pack(project["id"], stage)
                self.assertIn("临时样机编号甲", pack["system"])

    def test_default_outline_is_constructive_unless_audit_mode(self):
        project = projects.create_project("产品立项方案", seed_type="product", title="新硬件立项")
        headings_default = [h for h, _ in generate.editorial_policy.outline_headings(project)]
        self.assertNotIn("影响、反方与未知", headings_default)
        self.assertTrue(any("风险解法与需支持" in h for h in headings_default))

        project["constraints"] = {"risk_posture": "audit"}
        headings_audit = [h for h, _ in generate.editorial_policy.outline_headings(project)]
        self.assertTrue(any("反方证据与风险边界" in h for h in headings_audit))


if __name__ == "__main__":
    unittest.main()
