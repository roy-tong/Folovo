"""Tests for FOL-01: risk-tiered low-friction delivery, modes risk_tier, watch locking, and MCP handoffs."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import approval, mcp, modes, projects, review as review_mod, risk_delivery, watch


class RiskClassificationAndDeliveryTest(unittest.TestCase):
    def test_classify_content_risk_tiers_and_escalations(self) -> None:
        for kind in ("private_polish", "internal_ppt", "material_organize", "personal_notes"):
            self.assertEqual("low", risk_delivery.classify_content_risk(kind), kind)
        for kind in ("industry_analysis", "public_article", "product_spec", "external_deck"):
            self.assertEqual("standard", risk_delivery.classify_content_risk(kind), kind)
        for kind in ("brand_campaign", "external_distribution", "official_announcement"):
            self.assertEqual("elevated", risk_delivery.classify_content_risk(kind), kind)

        # Escalation flags override low defaults
        self.assertEqual("standard", risk_delivery.classify_content_risk("private_polish", public_facing=True))
        self.assertEqual("standard", risk_delivery.classify_content_risk("personal_notes", has_external_claims=True))
        self.assertEqual("elevated", risk_delivery.classify_content_risk("public_article", external_publish=True))

    def test_low_risk_direct_deliver_immediately_with_audit_and_business_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            draft = "# 周会整理\n\n本周完成了 3 项核心改进，赋能团队并打造闭环。"
            res = risk_delivery.direct_deliver(
                draft,
                task_kind="private_polish",
                output_dir=tmp,
                title="周会整理",
            )
            self.assertEqual("folovo.risk-delivery/1", res["schema"])
            self.assertTrue(res["ok"])
            self.assertTrue(res["delivered"])
            self.assertFalse(res["blocked"])
            self.assertTrue(res["editable"])
            self.assertEqual("low", res["risk_tier"])
            self.assertIn("topic_confirmation", res["skipped_gates"])
            self.assertIn("outline_confirmation", res["skipped_gates"])
            self.assertIn("evidence_gate_4_items", res["skipped_gates"])
            self.assertIn("hmac_human_approval", res["skipped_gates"])
            self.assertTrue(Path(res["deliverable_path"]).is_file())
            self.assertEqual(draft, Path(res["deliverable_path"]).read_text(encoding="utf-8"))
            self.assertTrue(Path(res["audit_path"]).is_file())
            # Audit log and business view are always recorded even at low risk
            self.assertGreaterEqual(len(res["audit_log"]["checks"]), 4)
            self.assertEqual("ovo.business-view/1", res["business_view"]["schema"])
            self.assertEqual("low", res["business_view"]["risk_tier"])
            self.assertEqual("completed", res["business_view"]["status"])
            # Filler detected as non-blocking warning
            self.assertTrue(res["display_warnings"])

    def test_standard_risk_surfaces_warnings_without_blocking_unless_hard_fail(self) -> None:
        # AI filler + uncited numbers -> display_warnings, not blocked
        draft_warn = "# 行业观察\n\n2026 年市场增长 42%，平台持续赋能团队并打造闭环。"
        res = risk_delivery.direct_deliver(draft_warn, task_kind="industry_analysis", title="行业观察")
        self.assertTrue(res["ok"])
        self.assertFalse(res["blocked"])
        self.assertEqual("standard", res["risk_tier"])
        self.assertEqual("PASS_WITH_GAP", res["verdict"])
        self.assertTrue(res["display_warnings"])

        # Hard FAIL: internal engine jargon leaked into public article
        draft_leak = "# 公开文章\n\n本次依据 evidence.jsonl 与 context_key 输出结论。"
        res_fail = risk_delivery.direct_deliver(draft_leak, task_kind="public_article", title="泄露测试")
        self.assertFalse(res_fail["ok"])
        self.assertTrue(res_fail["blocked"])
        self.assertEqual("FAIL", res_fail["verdict"])
        self.assertTrue(res_fail["blocking_reasons"])

        # Hard FAIL: empty draft
        res_empty = risk_delivery.direct_deliver("   ", task_kind="public_article", title="空稿")
        self.assertFalse(res_empty["ok"])
        self.assertTrue(res_empty["blocked"])

    def test_elevated_risk_enforces_evidence_gate_and_hmac_approval(self) -> None:
        text = "# 品牌公告\n\n我们发布了 v1.4.0 版本，支持 3 阶段艺术指导[E01]。"
        # Missing evidence & HMAC token -> blocked
        blocked = risk_delivery.direct_deliver(text, task_kind="official_announcement", title="品牌公告")
        self.assertFalse(blocked["ok"])
        self.assertTrue(blocked["blocked"])
        self.assertEqual("elevated", blocked["risk_tier"])
        self.assertGreaterEqual(len(blocked["blocking_reasons"]), 2)
        self.assertEqual("needs_decision", blocked["business_view"]["status"])

        # Valid 4+ evidence items + matching review + valid HMAC token -> delivered
        with tempfile.TemporaryDirectory() as tmp:
            old_secret = os.environ.get("FOLOVO_APPROVAL_SECRET")
            os.environ["FOLOVO_APPROVAL_SECRET"] = str(Path(tmp) / "secret")
            try:
                rec = {
                    "id": "R1",
                    "verdict": "PASS",
                    "content_sha256": review_mod.content_sha256(text),
                }
                token = approval.issue_confirmation("direct", "D1", rec, "roy")
                ok_res = risk_delivery.direct_deliver(
                    text,
                    task_kind="official_announcement",
                    output_dir=tmp,
                    title="品牌公告",
                    confirmation_token=token,
                    review_record=rec,
                    actor="roy",
                    evidence_items=["E01", "E02", "E03", "E04"],
                )
                self.assertTrue(ok_res["ok"], ok_res)
                self.assertFalse(ok_res["blocked"])
                self.assertEqual("roy", ok_res["approved_actor"])
                self.assertEqual("draft_delivered", ok_res["delivery_state"])
                self.assertTrue(ok_res["evidence_separation"]["signed_authorization"])
                self.assertFalse(ok_res["evidence_separation"]["independent_review"])
                self.assertFalse(ok_res["evidence_separation"]["external_receipt"])
                self.assertTrue(Path(ok_res["deliverable_path"]).is_file())
            finally:
                if old_secret is None:
                    os.environ.pop("FOLOVO_APPROVAL_SECRET", None)
                else:
                    os.environ["FOLOVO_APPROVAL_SECRET"] = old_secret

    def test_fix03_and_fix04_blocks_risk_downgrade_and_separates_three_proofs(self) -> None:
        text = "# 正式公告\n\n产品 v1.5.1 已完成全部回归测试[E01]。"

        # FIX-03: Explicit risk_tier CANNOT downgrade external_publish or official_announcement to low
        with self.assertRaises(ValueError):
            risk_delivery.direct_deliver(
                text, task_kind="private_polish", external_publish=True, risk_tier="low"
            )
        with self.assertRaises(ValueError):
            risk_delivery.direct_deliver(
                text, task_kind="official_announcement", risk_tier="standard"
            )
        # Escalation (low -> elevated) IS permitted
        escalated = risk_delivery.direct_deliver(text, task_kind="private_polish", risk_tier="elevated")
        self.assertEqual("elevated", escalated["risk_tier"])
        self.assertEqual("low", escalated["baseline_risk_tier"])
        self.assertTrue(escalated["blocked"])

        # FIX-04: Signed auth CANNOT substitute for external_receipt (external_publish) or independent_review (high)
        with tempfile.TemporaryDirectory() as tmp:
            old_secret = os.environ.get("FOLOVO_APPROVAL_SECRET")
            os.environ["FOLOVO_APPROVAL_SECRET"] = str(Path(tmp) / "secret")
            try:
                sha = review_mod.content_sha256(text)
                rec = {"id": "R1", "verdict": "PASS", "content_sha256": sha}
                token = approval.issue_confirmation("direct", "D1", rec, "roy")

                # 1. external_publish with signed auth ONLY -> MUST block (missing external_receipt / gateway)
                ext_blocked = risk_delivery.direct_deliver(
                    text, task_kind="official_announcement", external_publish=True,
                    confirmation_token=token, review_record=rec, actor="roy",
                    evidence_items=["E01", "E02", "E03", "E04"],
                )
                self.assertTrue(ext_blocked["blocked"])
                self.assertEqual("blocked_pending_gateway", ext_blocked["delivery_state"])
                self.assertEqual("growovo.action_gateway", ext_blocked["gateway_required"])
                self.assertTrue(ext_blocked["evidence_separation"]["signed_authorization"])
                self.assertFalse(ext_blocked["evidence_separation"]["external_receipt"])

                # 2. external_publish WITH valid external_receipt -> external_published
                ext_ok = risk_delivery.direct_deliver(
                    text, task_kind="official_announcement", external_publish=True,
                    confirmation_token=token, review_record=rec, actor="roy",
                    evidence_items=["E01", "E02", "E03", "E04"],
                    external_receipt={
                        "receipt_id": "gw-rcpt-01", "gateway": "growovo.action_gateway",
                        "external_url": "https://x.com/elliwoodtong/status/123", "status": "confirmed",
                    },
                )
                self.assertTrue(ext_ok["ok"], ext_ok)
                self.assertEqual("external_published", ext_ok["delivery_state"])
                self.assertTrue(ext_ok["evidence_separation"]["external_receipt"])

                # 3. High risk with signed auth ONLY (no distinct independent reviewer) -> MUST block
                high_blocked = risk_delivery.direct_deliver(
                    text, task_kind="contract_signoff",
                    confirmation_token=token, review_record=rec, actor="roy",
                    evidence_items=["E01", "E02", "E03", "E04"],
                )
                self.assertTrue(high_blocked["blocked"])
                self.assertFalse(high_blocked["evidence_separation"]["independent_review"])

                # 4. High risk with same actor as reviewer -> still blocked
                high_self_rev = risk_delivery.direct_deliver(
                    text, task_kind="contract_signoff",
                    confirmation_token=token, review_record=rec, actor="roy",
                    independent_review_record={"reviewer": "roy", "verdict": "PASS", "content_sha256": sha},
                    evidence_items=["E01", "E02", "E03", "E04"],
                )
                self.assertTrue(high_self_rev["blocked"])

                # 5. High risk with distinct independent reviewer -> draft_delivered
                high_ok = risk_delivery.direct_deliver(
                    text, task_kind="contract_signoff",
                    confirmation_token=token, review_record=rec, actor="roy",
                    independent_review_record={"reviewer": "alice-qa", "verdict": "PASS", "content_sha256": sha},
                    evidence_items=["E01", "E02", "E03", "E04"],
                )
                self.assertTrue(high_ok["ok"], high_ok)
                self.assertEqual("draft_delivered", high_ok["delivery_state"])
                self.assertTrue(high_ok["evidence_separation"]["independent_review"])
            finally:
                if old_secret is None:
                    os.environ.pop("FOLOVO_APPROVAL_SECRET", None)
                else:
                    os.environ["FOLOVO_APPROVAL_SECRET"] = old_secret

    def test_fail_soft_standalone_without_ovo_acceptance(self) -> None:
        with mock.patch.object(risk_delivery, "_load_ovo_acceptance", return_value=None):
            self.assertEqual("low", risk_delivery.classify_content_risk("internal_ppt"))
            res = risk_delivery.direct_deliver("# 内部备忘\n\n记录三条工作要点。", task_kind="internal_ppt")
            self.assertTrue(res["ok"])
            self.assertFalse(res["blocked"])
            self.assertEqual("ovo.business-view/1", res["business_view"]["schema"])

    def test_modes_gate_policy_respects_risk_tier(self) -> None:
        low_pol = modes.gate_policy("copilot", risk_tier="low")
        self.assertFalse(low_pol["final_approval"])
        self.assertFalse(low_pol["topic_confirmation"])
        self.assertFalse(low_pol["outline_confirmation"])
        self.assertTrue(low_pol["auto_deliver"])

        std_pol = modes.gate_policy("copilot")
        self.assertTrue(std_pol["final_approval"])
        self.assertTrue(std_pol["topic"])
        self.assertTrue(std_pol["outline"])

        elev_pol = modes.gate_policy("delegated", risk_tier="elevated")
        self.assertTrue(elev_pol["final_approval"])
        self.assertTrue(elev_pol["topic_confirmation"])
        self.assertTrue(elev_pol["outline_confirmation"])

    def test_watch_uses_file_lock_and_atomic_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_home = os.environ.get("FOLOVO_HOME")
            os.environ["FOLOVO_HOME"] = tmp
            try:
                proj = projects.create_project("锁测试项目", seed_type="idea")
                pid = proj["id"]
                watch.create(pid, interval_hours=12, by="roy", now="2026-12-15T00:00:00+00:00")
                lock_file = watch._path().parent / (watch.WATCH_FILE + ".lock")
                self.assertTrue(lock_file.is_file())
                self.assertTrue(watch._path().is_file())
            finally:
                if old_home is None:
                    os.environ.pop("FOLOVO_HOME", None)
                else:
                    os.environ["FOLOVO_HOME"] = old_home

    def test_mcp_surfaces_direct_deliver_askovo_import_and_storyboard_handoff_within_12_tools(self) -> None:
        self.assertEqual(12, len(mcp.TOOLS))
        mcp_lines = len(Path(mcp.__file__).read_text(encoding="utf-8").splitlines())
        self.assertLess(mcp_lines, 800, f"mcp.py grew to {mcp_lines} lines")

        # 1. direct_deliver via folovo_export & folovo_draft
        with tempfile.TemporaryDirectory() as tmp:
            exp = mcp._call_tool("folovo_export", {
                "format": "direct_deliver",
                "draft": "# 内部草稿\n\n第一条结论。",
                "task_kind": "private_polish",
                "title": "内部草稿",
                "out": tmp,
            })
            self.assertFalse(exp.get("isError"), exp)
            exp_doc = json.loads(exp["content"][0]["text"])
            self.assertTrue(exp_doc["delivered"])
            self.assertFalse(exp_doc["blocked"])

            drf = mcp._call_tool("folovo_draft", {
                "action": "direct_deliver",
                "draft": "# 个人笔记\n\n快速记录。",
                "task_kind": "personal_notes",
            })
            self.assertFalse(drf.get("isError"), drf)
            self.assertTrue(json.loads(drf["content"][0]["text"])["delivered"])

            # 2. import_askovo_reasoning via folovo_context
            reasoning = {
                "study_id": "study-fol01",
                "decision_question": "低摩擦内容交付能否减少人工确认耗时？",
                "nodes": {
                    "scene": "日常写作润色", "user": "创始人", "pain": "审批过重",
                    "need": "按风险分层交付", "feature": "direct_deliver",
                    "product": "Folovo", "business": "提升日常复购使用率",
                },
                "evidence_refs": ["E01"],
            }
            ctx = mcp._call_tool("folovo_context", {
                "action": "import_askovo_reasoning",
                "askovo_reasoning": reasoning,
            })
            self.assertFalse(ctx.get("isError"), ctx)
            ctx_doc = json.loads(ctx["content"][0]["text"])
            self.assertEqual("askovo", ctx_doc["origin_product"])
            try:
                from ovo_acceptance import handoff_pipeline as _hp  # noqa: F401
                self.assertIn("handoff_receipt", ctx_doc)
            except ImportError:
                self.assertIn("seven_nodes", ctx_doc)

            # 3. storyboard_handoff via folovo_export (requires valid HMAC confirmation_token)
            old_secret = os.environ.get("FOLOVO_APPROVAL_SECRET")
            os.environ["FOLOVO_APPROVAL_SECRET"] = str(Path(tmp) / "secret")
            try:
                draft_text = "已审核通过的分镜脚本内容。"
                rev = {"id": "R-sb", "verdict": "PASS", "content_sha256": review_mod.content_sha256(draft_text)}
                tok = approval.issue_confirmation("proj-sb", "D1", rev, "roy")
                sb = mcp._call_tool("folovo_export", {
                    "format": "storyboard_handoff",
                    "project": "proj-sb",
                    "draft_id": "D1",
                    "draft_text": draft_text,
                    "title": "Folovo 分镜测试",
                    "shots": [{"description": "开场镜头", "sources": [{"ref": "E01", "url": "https://example.org", "title": "Ref"}]}],
                    "confirmation_token": tok,
                    "review": rev,
                    "actor": "roy",
                })
                self.assertFalse(sb.get("isError"), sb)
                sb_doc = json.loads(sb["content"][0]["text"])
                self.assertEqual("ovo.storyboard-handoff/1", sb_doc["schema"])
                self.assertEqual("roy", sb_doc["approval"]["actor"])
                try:
                    from ovo_acceptance import handoff_pipeline as _hp2  # noqa: F401
                    self.assertIn("handoff_receipt", sb_doc)
                except ImportError:
                    self.assertEqual("ovo.storyboard-handoff/1", sb_doc["schema"])
            finally:
                if old_secret is None:
                    os.environ.pop("FOLOVO_APPROVAL_SECRET", None)
                else:
                    os.environ["FOLOVO_APPROVAL_SECRET"] = old_secret


if __name__ == "__main__":
    unittest.main()
