"""质量门回归：批准绑定审查记录，变体独立核查，来源归并，缺口豁免有期限。

这些用例对应 2026-11-30 复审的 T-01..T-05。每条都从"会发生什么错误"出发，
而不是只断言函数返回值。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest

from folovo import agent, deck, exporting, generate, host_context, knowledge, platforms, projects, research, review
from folovo.normalize import iso, now_utc
from tests.approval_support import approve

FILLER = "这一段是补充背景说明，用来满足平台的最小长度限制，不包含新的事实主张。"


def pad(markdown: str, minimum: int = 260) -> str:
    while len(re.sub(r"\s", "", markdown)) < minimum:
        markdown += "\n\n" + FILLER
    return markdown


def item(index: int, title: str, summary: str, url: str, kind: str = "web_article", excerpt: str = "") -> dict:
    return {
        "id": f"it{index}",
        "evidence_id": f"E{index:02d}",
        "source": {"id": "official" if kind == "official" else f"src{index}", "name": "来源", "kind": kind},
        "title": title,
        "summary": summary,
        "content_excerpt": excerpt,
        "url": url,
        "url_page": url,
        "content_hash": f"sha1:{index}",
        "published_at": iso(now_utc()),
        "fetched_at": iso(now_utc()),
        "lang": "zh",
        "category": "industry",
        "native": {},
        "query": {},
        "rank_score": 90,
        "cluster_id": "",
        "duplicate_of": None,
        "also_seen_in": [],
        "duplicate_count": 1,
    }


class ReviewGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.pid = "gate-project"
        projects.create_project("某公司发布 Product X", seed_type="event", project_id=self.pid, title="某公司发布 Product X")
        items = [
            item(1, "官方发布页", "公司于 2025 年发布 Product X。", "https://example.com/official", "official", "公司于 2025 年 11 月发布 Product X，定价 99 美元/月，支持 3 个并发任务。"),
            item(2, "媒体报道 A", "行业增长 30%。", "https://media-a.example.com/report", excerpt="行业今年增长 30%，主要来自中小团队。"),
            item(3, "媒体报道 B", "另一家媒体补充。", "https://media-b.example.com/report"),
        ]
        projects.write_jsonl(self.pid, "items.jsonl", items)
        projects.write_jsonl(self.pid, "facts.jsonl", [])
        projects.write_json(
            self.pid,
            "coverage.json",
            {
                "project_id": self.pid,
                "items": 3,
                "facts": 0,
                "independent_sources": 3,
                "official_sources": 1,
                "seed_sources": 0,
                "gaps": [],
            },
        )
        self.canonical = pad(
            "# 某公司发布 Product X\n\n"
            "公司于 2025 年发布 Product X，定价 99 美元/月[E01]。\n\n"
            "行业今年增长 30%，主要来自中小团队[E02]。"
        )

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def write_draft(self, draft: dict) -> None:
        projects.write_json(self.pid, f"drafts/{draft['id']}.json", draft)

    def canonical_draft(self, markdown: str = "", variants=None) -> dict:
        return {
            "id": "D1",
            "project_id": self.pid,
            "outline_id": "O1",
            "platform": "x",
            "canonical": True,
            "markdown": markdown or self.canonical,
            "citations": {},
            "claim_ledger": [],
            "word_count": 200,
            "status": "draft_ready",
            "variants": variants or [],
        }

    def write_variant(self, markdown: str) -> dict:
        variant = {
            "id": "D1-xiaohongshu",
            "platform": "xiaohongshu",
            "markdown": markdown,
            "status": "generated",
        }
        self.write_draft(variant)
        return variant

    def test_old_revision_draft_is_blocked_at_review_approve_export_and_deck(self) -> None:
        self.write_draft(self.canonical_draft())
        reviewed = review.review_draft(self.pid, "D1")
        approved = approve(self.pid, "D1")
        self.assertEqual(0, reviewed["host_context_revision"])
        self.assertEqual(0, approved["draft"]["approved_review"]["host_context_revision"])

        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/constraints/length", "value": 1200}],
        })
        self.assertEqual(1, project["host_context_revision"])
        stale = projects.read_json(self.pid, "drafts/D1.json", {})
        self.assertNotIn("approved_review", stale)
        for call in (
            lambda: review.review_draft(self.pid, "D1"),
            lambda: approve(self.pid, "D1"),
            lambda: review.export_draft(self.pid, "D1"),
            lambda: deck.build_brief(self.pid, "D1"),
        ):
            with self.assertRaisesRegex(ValueError, "失效|revision"):
                call()

        regenerated = generate.apply_response(self.pid, "draft", {
            "markdown": self.canonical, "host_context_revision": 1})
        self.assertEqual(1, regenerated["host_context_revision"])
        regenerated = dict(regenerated, platform="x", variants=[])
        self.write_draft(regenerated)
        current_review = review.review_draft(self.pid, "D1")
        self.assertEqual(1, current_review["host_context_revision"])
        approve(self.pid, "D1")
        self.assertTrue(review.export_draft(self.pid, "D1")["path"])

    def test_export_requires_approval_bound_to_current_canonical_review(self) -> None:
        self.write_draft(self.canonical_draft())
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")
        if knowledge.shared_artifacts() is not None:
            handoff = exporting.export_artifact(self.pid)
            self.assertEqual(self.canonical, handoff["artifact"]["content"])
            self.assertEqual("not_submitted", handoff["artifact"]["delivery_state"])
            self.assertEqual(handoff["digest"], exporting.export_artifact(self.pid)["digest"])
        changed = dict(self.canonical_draft(self.canonical + "\n\n补充一句已重新送审的话。"))
        self.write_draft(changed)
        review.review_draft(self.pid, "D1")
        legacy_approved = dict(projects.read_json(self.pid, "drafts/D1.json", {}), status="approved")
        self.write_draft(legacy_approved)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            review.export_draft(self.pid, "D1")
        if knowledge.shared_artifacts() is not None:
            with self.assertRaisesRegex(ValueError, "批准|approve"):
                exporting.export_artifact(self.pid)

        approve(self.pid, "D1")
        approved = projects.read_json(self.pid, "drafts/D1.json", {})
        approved["approved_review"]["content_sha256"] = ""
        self.write_draft(approved)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            review.export_draft(self.pid, "D1")

    def test_variant_export_requires_its_own_current_approval_evidence(self) -> None:
        clean = pad("# Product X 体验\n\n只讨论产品体验，不引入新的数字主张。\n\n#AI #科技 #产品")
        self.write_variant(clean)
        self.write_draft(self.canonical_draft(variants=[{
            "platform": "xiaohongshu", "draft_id": "D1-xiaohongshu", "status": "generated"}]))
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")
        approved = projects.read_json(self.pid, "drafts/D1-xiaohongshu.json", {})
        self.assertEqual("R-D1-xiaohongshu", approved["approved_review"]["review_id"])
        self.assertTrue(approved["approved_review"]["content_sha256"])

        changed = dict(approved, markdown=clean + "\n\n补一句重新送审但尚未批准的话。", status="generated")
        self.write_draft(changed)
        review.review_draft(self.pid, "D1-xiaohongshu")
        legacy_approved = dict(projects.read_json(self.pid, "drafts/D1-xiaohongshu.json", {}), status="approved")
        self.write_draft(legacy_approved)
        with self.assertRaisesRegex(ValueError, "批准|approve"):
            review.export_draft(self.pid, "D1", platform="xiaohongshu")

    def test_approve_requires_review_record(self) -> None:
        self.write_draft(self.canonical_draft())
        with self.assertRaises(ValueError) as caught:
            approve(self.pid, "D1")
        self.assertIn("审查记录", str(caught.exception))

    def test_approve_rejects_content_changed_after_review(self) -> None:
        self.write_draft(self.canonical_draft())
        quality = review.review_draft(self.pid, "D1")
        self.assertNotEqual(quality["verdict"], "FAIL")
        approve(self.pid, "D1")
        changed = dict(
            self.canonical_draft(self.canonical.replace("[E01]。", "[E01]。补充了一句未复核的话。")),
            status="approved",
        )
        self.write_draft(changed)
        with self.assertRaises(ValueError) as caught:
            approve(self.pid, "D1")
        self.assertIn("修改", str(caught.exception))

    def test_approve_rejects_review_of_another_draft(self) -> None:
        self.write_draft(self.canonical_draft())
        review.review_draft(self.pid, "D1")
        second = dict(self.canonical_draft(), id="D2", status="draft_ready")
        projects.write_json(self.pid, "drafts/D2.json", second)
        with self.assertRaises(ValueError) as caught:
            approve(self.pid, "D2")
        self.assertIn("不匹配", str(caught.exception))

    def test_variant_with_wrong_number_fails_review_and_export(self) -> None:
        variant = pad(
            "# Product X 值不值\n\n"
            "公司发布 Product X，定价 999 美元/月[E01]。\n\n"
            "#AI #科技 #产品"
        )
        self.write_variant(variant)
        self.write_draft(self.canonical_draft(variants=[{"platform": "xiaohongshu", "draft_id": "D1-xiaohongshu", "status": "generated"}]))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["verdict"], "FAIL")
        self.assertEqual(quality["checks"]["variants"][0]["verdict"], "FAIL")
        with self.assertRaises(ValueError):
            approve(self.pid, "D1")
        with self.assertRaises(ValueError):
            review.export_draft(self.pid, "D1", platform="xiaohongshu")

    def test_variant_tamper_after_approval_blocks_export(self) -> None:
        clean = pad(
            "# Product X 体验说明\n\n"
            "这篇只讨论产品体验与团队协作方式，不引入新的数字主张。\n\n"
            "整体感受是流程更顺，适合小团队先跑一轮再看。\n\n"
            "#AI #科技 #产品"
        )
        self.write_variant(clean)
        self.write_draft(self.canonical_draft(variants=[{"platform": "xiaohongshu", "draft_id": "D1-xiaohongshu", "status": "generated"}]))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["verdict"], "PASS")
        approved = approve(self.pid, "D1")
        self.assertIn("D1-xiaohongshu", approved["approved_variants"])
        exported = review.export_draft(self.pid, "D1", platform="xiaohongshu")
        self.assertTrue(exported["path"])
        tampered = dict(self.write_variant(clean + "\n\n后来有人补了一段没有送审的内容。"), status="approved")
        self.write_draft(tampered)
        with self.assertRaises(ValueError) as caught:
            review.export_draft(self.pid, "D1", platform="xiaohongshu")
        self.assertIn("修改", str(caught.exception))

    def test_reprints_count_as_one_independent_source(self) -> None:
        items = [
            item(1, "同一篇报道", "同一篇报道的正文。", "https://a.example.com/story"),
            item(2, "同一篇报道", "同一篇报道的正文。", "https://b.example.com/story"),
            item(3, "同一篇报道", "同一篇报道的正文。", "https://c.example.com/story"),
        ]
        projects.write_jsonl(self.pid, "items.jsonl", items)
        markdown = pad(
            "# 转载测试\n\n"
            "同一篇报道被三家媒体转载[E01][E02][E03]。\n\n"
            "这说明来源数量不等于独立来源数量。"
        )
        self.write_draft(self.canonical_draft(markdown))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["checks"]["source_diversity"], 1)
        self.assertEqual(quality["verdict"], "FAIL")
        self.assertIn("转载已合并", " ".join(issue["message"] for issue in quality["issues"]))

    def test_number_matching_is_not_substring(self) -> None:
        projects.write_jsonl(
            self.pid,
            "items.jsonl",
            [item(1, "出货量报告", "摘要不含数字。", "https://example.com/report", excerpt="2025 年出货量 1,000 台。")],
        )
        self.write_draft(self.canonical_draft(pad("# 出货量\n\n出货量 100 台[E01]。")))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["checks"]["number_issues"], 1)

        self.write_draft(self.canonical_draft(pad("# 出货量\n\n出货量 1,000 台[E01]。")))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["checks"]["number_issues"], 0)

        self.write_draft(self.canonical_draft(pad("# 出货量\n\n出货量 1,000 美元[E01]。")))
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["checks"]["number_issues"], 1)

    def test_polish_single_source_is_not_blocked_by_external_diversity(self) -> None:
        project = projects.load_project(self.pid)
        project["intent"] = "polish"
        project["production_plan"] = {
            "intent": "polish",
            "evidence": {"min_external_items": 0, "min_independent_sources": 0, "official_required": False},
            "required_stages": ["intake", "draft", "review", "export"],
            "optional_stages": ["research", "topics", "outline", "deck"],
        }
        projects.save_project(project)
        projects.write_jsonl(self.pid, "items.jsonl", [item(1, "用户原文", "用户提供的完整原文。", "local://seed")])
        markdown = pad("# 用户原文润色\n\n保留原文事实与边界[E01]，只调整表达。")
        self.write_draft(self.canonical_draft(markdown))
        quality = review.review_draft(self.pid, "D1")
        self.assertNotEqual(quality["verdict"], "FAIL")
        self.assertEqual(quality["checks"]["source_diversity"], 1)
        self.assertEqual(quality["checks"]["number_issues"], 0)

    def test_polish_next_skips_research_topics_and_outline(self) -> None:
        project = projects.load_project(self.pid)
        project["intent"] = "polish"
        project["intake"] = {"status": "confirmed"}
        projects.save_project(project)
        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "draft")
        self.assertEqual(step["next_tool"], "folovo_apply")
        self.assertIn("folovo apply", step["next_command"])

    def test_newsletter_fallback_does_not_drop_section_body(self) -> None:
        markdown = (
            "# 研发原则\n\n"
            "## 第一节\n\n保留第一个完整事实。\n\n"
            "## 第二节\n\n保留第二个完整事实。\n\n"
            "## 第三节\n\n保留第三个完整事实。\n\n"
            "## 第四节\n\n保留第四个完整事实。"
        )
        adapted = platforms.adapt_fallback(markdown, "newsletter")
        for fact in ("第一个完整事实", "第二个完整事实", "第三个完整事实", "第四个完整事实"):
            self.assertIn(fact, adapted)

    def test_gap_acceptance_expires_when_evidence_changes(self) -> None:
        pid = "stale-gap"
        projects.create_project("某公司新品发布", seed_type="company", project_id=pid)
        project = projects.load_project(pid)
        project["intake"] = {"status": "confirmed"}
        projects.save_project(project)
        rows = [item(index, f"报道 {index}", f"背景 {index}", f"https://{index}.example.com/story") for index in range(1, 5)]
        projects.write_jsonl(pid, "items.jsonl", rows)
        projects.write_jsonl(pid, "facts.jsonl", [])
        projects.write_json(pid, "coverage.json", research.coverage(pid))
        first = research.gate(pid)
        self.assertTrue(first["blocked"])
        self.assertIn("官方", " ".join(first["blockers"]))
        research.accept_gap(pid, note="内部快速验证")
        accepted = research.gate(pid)
        self.assertFalse(accepted["blocked"])
        self.assertTrue(accepted["accepted"])

        projects.append_jsonl(pid, "items.jsonl", item(5, "补充报道", "新增一条证据", "https://5.example.com/story"))
        projects.write_json(pid, "coverage.json", research.coverage(pid))
        stale = research.gate(pid)
        self.assertTrue(stale["blocked"])
        self.assertFalse(stale["accepted"])
        self.assertTrue(stale["accepted_stale"])
        self.assertIn("证据已变化", stale["stale_reason"])

    def test_approval_requires_a_named_human_and_records_the_binding(self) -> None:
        self.write_draft(self.canonical_draft())
        review.review_draft(self.pid, "D1")
        with self.assertRaisesRegex(ValueError, "具名批准人"):
            review.approve_draft(self.pid, "D1", actor=" ")
        with self.assertRaisesRegex(ValueError, "confirmation"):
            review.approve_draft(self.pid, "D1", actor="editor-roytong")
        approved = approve(self.pid, "D1", actor="editor-roytong",
                           note="accepted for publication")
        record = approved["draft"]["approved_review"]
        self.assertEqual("editor-roytong", record["actor"])
        self.assertEqual("cli", record["channel"])
        self.assertEqual(approved["review"]["verdict"], record["review_verdict"])
        self.assertEqual(approved["review"]["content_sha256"], record["content_sha256"])
        self.assertEqual(approved["review"]["id"], record["review_id"])
        self.assertTrue(record["approved_at"])
        projects.require_current_approval(
            projects.load_project(self.pid), approved["draft"], approved["review"])

    def test_non_passing_review_needs_an_explicit_exception(self) -> None:
        self.write_draft(self.canonical_draft())
        quality = review.review_draft(self.pid, "D1")
        quality["verdict"] = "UNCHECKED"
        projects.write_json(self.pid, "reviews/R1.json", quality)
        with self.assertRaisesRegex(ValueError, "显式例外"):
            review.approve_draft(self.pid, "D1", actor="editor")
        with self.assertRaisesRegex(ValueError, "必须记录原因"):
            review.approve_draft(self.pid, "D1", actor="editor", allow_unchecked=True)
        approved = approve(
            self.pid, "D1", actor="editor", allow_unchecked=True,
            exception_reason="外部来源暂时不可达，编辑接受带缺口发布")
        self.assertEqual("UNCHECKED", approved["draft"]["approved_review"]["review_verdict"])
        self.assertIn("外部来源", approved["draft"]["approved_review"]["exception_reason"])
        artifact = exporting.export_artifact(self.pid, "D1")["artifact"]
        self.assertEqual("editor", artifact["approval"]["actor"])
        self.assertEqual("UNCHECKED", artifact["approval"]["review_verdict"])
        self.assertIn("外部来源", artifact["approval"]["exception_reason"])

    def test_approval_confirmation_is_bound_and_expires(self) -> None:
        from datetime import datetime, timedelta, timezone
        from folovo import approval

        self.write_draft(self.canonical_draft())
        quality = review.review_draft(self.pid, "D1")
        token = approval.issue_confirmation(self.pid, "D1", quality, "editor")
        payload = approval.verify_confirmation(token, self.pid, "D1", quality)
        self.assertEqual("editor", payload["actor"])
        with self.assertRaisesRegex(ValueError, "different|does not match|current review"):
            approval.verify_confirmation(token, self.pid, "D2", quality)
        old = datetime.now(timezone.utc) - timedelta(seconds=approval.TOKEN_TTL_SECONDS + 1)
        expired = approval.issue_confirmation(
            self.pid, "D1", quality, "editor", issued_at=old.isoformat())
        with self.assertRaisesRegex(ValueError, "expired"):
            approval.verify_confirmation(expired, self.pid, "D1", quality)

    def test_approval_secret_preserves_whitespace_bytes(self) -> None:
        from unittest import mock
        from folovo import approval

        secret = b"a" * 31 + b" "
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            handle.write(secret + b"\n")
            path = handle.name
        try:
            with mock.patch.dict(os.environ, {"FOLOVO_APPROVAL_SECRET": path}):
                self.assertEqual(secret, approval._secret())
                self.assertEqual(secret, approval._secret())
        finally:
            os.unlink(path)

    def test_cli_approval_refuses_a_non_tty(self) -> None:
        import argparse
        import contextlib
        import io
        from unittest import mock
        from folovo import cli

        args = argparse.Namespace(project=self.pid, draft_id="D1", actor="editor",
                                  allow_unchecked=False, exception_reason="",
                                  note="")
        with mock.patch("sys.stdin.isatty", return_value=False), \
                mock.patch("sys.stdout.isatty", return_value=False), \
                contextlib.redirect_stderr(io.StringIO()) as error:
            code = cli.cmd_approve(args)
        self.assertEqual(2, code)
        self.assertIn("TTY", error.getvalue())

    def test_mcp_approve_returns_a_human_confirmation_request(self) -> None:
        from folovo import mcp

        payload = mcp._call_tool("folovo_review", {"action": "approve", "project": self.pid})
        result = json.loads(payload["content"][0]["text"])
        self.assertEqual("human_confirmation_required", result["status"])
        self.assertFalse(result["approved"])
        self.assertIn("--actor", result["next_command"])


if __name__ == "__main__":
    unittest.main()
