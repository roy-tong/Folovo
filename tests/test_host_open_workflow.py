from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import agent, cli, generate, host_context, intake, mcp, projects, research, review


class HostOpenWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "一篇需要润色的现有文章", seed_type="article", intent="polish",
            platform="wechat", audience="技术读者")
        self.pid = self.project["id"]
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old
        self.tmp.cleanup()

    def test_fact_pack_updates_replays_and_explicitly_retracts_by_source_project(self):
        import hashlib

        def csha(obj):
            return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

        def with_rec(rec):
            body = {k: v for k, v in rec.items() if k != "record_sha256"}
            return dict(body, record_sha256=csha(body))

        pack_path = Path(self.tmp.name) / "same-name.json"

        def fact(claim_id, statement, scope="local", project="p1"):
            sd = csha({"statement": statement, "scope": scope, "conditions": [], "limitations": ["local only"]})
            ev = with_rec({"id": "E-" + claim_id, "project_id": project, "summary": "controlled run", "evidence_class": "primary_empirical",
                           "verification_status": "PASS", "verification_authority": "MACHINE_CHECKED", "lifecycle_scope": "active"})
            lk = with_rec({"id": "L-" + claim_id, "source_id": claim_id, "target_id": ev["id"], "relation": "supported_by",
                           "confidence": "registered_deterministic", "claim_digest": sd})
            return {
                "claim_id": claim_id, "claim_version": 1, "claim": statement, "status": "supported", "scope": scope,
                "conditions": [], "evidence_classes": ["primary_empirical"], "evidence_ids": [ev["id"]], "limitations": ["local only"],
                "statement_digest": sd, "evidence_records": [ev], "support_links": [lk], "verification_receipts": [],
            }

        def sync(source_project, facts, withdrawals=None):
            gen = "2026-12-23T00:00:00+00:00"
            excl = [] if facts else ["C-unlisted"]
            body = {
                "schema": "resovo.scientific-fact-pack/2", "project_id": source_project,
                "generated_at": gen, "facts": facts, "withdrawals": withdrawals or [],
                "excluded_unverified_claim_ids": excl,
            }
            doc = dict(body, pack_digest=csha({"project_id": source_project, "generated_at": gen,
                                             "facts": facts, "withdrawals": withdrawals or [],
                                             "excluded_unverified_claim_ids": excl}))
            pack_path.write_text(json.dumps(doc), encoding="utf-8")
            return research.add_fact_pack(self.pid, str(pack_path))

        first = sync("p1", [fact("C1", "Robots arrive in 20 seconds."), fact("C2", "Operators carry batteries.")])
        self.assertEqual(2, first["added"])
        replay = sync("p1", [fact("C1", "Robots arrive in 20 seconds."), fact("C2", "Operators carry batteries.")])
        self.assertEqual(2, replay["unchanged"])
        changed = sync("p1", [fact("C1", "Robots arrive in 30 seconds.", "narrow")])
        self.assertEqual(1, changed["updated"])
        self.assertEqual([], changed["retracted"])
        sync("p2", [fact("C1", "Another project keeps this statement.", project="p2")])

        # Omission and excluded_unverified_claim_ids never retract; only authorized withdrawals do.
        not_retracted = sync("p1", [], [])
        self.assertEqual([], not_retracted["retracted"])
        bad_w = sync("p1", [], [{"claim_id": "C1", "authorization": {"fake": True}}])
        self.assertEqual([], bad_w["retracted"])
        self.assertTrue(any(r["status"] == "withdrawal" for r in bad_w["refused"]))

        auth = with_rec({"id": "J-W1", "project_id": "p1", "actor_type": "HUMAN_SIGNED", "actor_name": "owner",
                         "outcome": "APPROVED", "confirmation_channel": "cli_confirmed", "approval_receipt_sha256": "a" * 64,
                         "target_ids": ["C1"], "target_versions": {"C1": 2}})
        withdrawn = sync("p1", [], [{"claim_id": "C1", "authorization": auth}])
        self.assertEqual(["C1"], withdrawn["retracted"])

        items = [i for i in projects.read_jsonl(self.pid, "items.jsonl")
                 if i["source"].get("kind") == "scientific_fact"]
        self.assertEqual({("p1", "C2"), ("p2", "C1")},
                         {(i["source"]["project_id"], i["source"]["claim_id"]) for i in items})
        prompt = generate.prompt_pack(self.pid, "draft")["user"]
        self.assertNotIn("20 seconds", prompt)
        self.assertIn("Operators carry batteries", prompt)
        history = projects.read_jsonl(self.pid, "fact-pack-history.jsonl")
        self.assertEqual(["superseded", "retracted"], [row["event"] for row in history])

    def test_strategy_wait_is_invalidated_by_draft_and_review_gate_survives(self):
        def next_mcp(planning):
            res = mcp._call_tool("folovo_next", {"project": self.pid, "planning": planning})
            return json.loads(res["content"][0]["text"])
        packet = next_mcp({})["strategy"]["request"]
        p = dict(basis=packet["basis"], producer_id="editor", decision="wait", phases=[],
                 reason="await draft", alternative="request material", revisit_when="draft arrives")
        self.assertIsNone(next_mcp({"proposal": p})["next_tool"])
        generate.apply_response(self.pid, "draft", {"markdown": "# Title\n\nRevised copy."})
        changed = next_mcp({})
        self.assertEqual("awaiting_host", changed["strategy"]["status"])
        self.assertEqual("folovo_review", changed["workflow_gate"]["next_tool"])
        p.update(basis=changed["strategy"]["request"]["basis"], decision="plan",
                 phases=[dict(scope="draft", start_when="now", choices=["folovo_review"],
                              rationale="check citations", observe="review findings", stop_if="version changes")])
        accepted = next_mcp({"proposal": p})
        self.assertEqual("folovo_review", accepted["next_tool"])
        self.assertEqual(["folovo_review"], accepted["strategy"]["current_choices"])

    def test_host_draft_goes_directly_to_review_without_research_topics_or_outline(self):
        result = generate.apply_response(self.pid, "draft", {
            "markdown": "# 原有标题\n\n这是宿主根据现有文章完成的润色稿，不新增事实。",
            "claim_ledger": [],
        }, provenance={"host": "kimi", "session": "real-task"})
        self.assertEqual("draft_ready", result["status"])
        step = agent.next_step(self.pid)
        self.assertEqual("review", step["stage"])
        self.assertEqual("folovo_review", step["next_tool"])
        self.assertEqual([], projects.read_jsonl(self.pid, "items.jsonl"))
        self.assertEqual([], projects.read_json(self.pid, "topics.json", []))
        project = projects.load_project(self.pid)
        self.assertEqual(["research", "topics", "outline"], project["open_path"]["skipped_stages"])

    def test_short_polish_draft_does_not_inherit_research_and_article_length_gates(self):
        generate.apply_response(self.pid, "draft", {"markdown": "# 短稿\n\n只润色已有原文，不新增事实。"})
        result = review.review_draft(self.pid, "D1")
        self.assertEqual("PASS", result["verdict"], result["issues"])
        self.assertEqual("not_applicable_polish", result["checks"]["research_gate"])
        self.assertNotIn("独立来源", json.dumps(result["issues"], ensure_ascii=False))

    def test_polish_number_change_against_original_fails(self):
        project = projects.load_project(self.pid)
        project["seed"]["text"] = "原文包含 3 个模块。"
        projects.save_project(project)
        generate.apply_response(self.pid, "draft", {"markdown": "润色后包含 4 个模块。"})
        result = review.review_draft(self.pid, "D1")
        self.assertEqual("FAIL", result["verdict"])
        self.assertIn("4", json.dumps(result["number_examples"], ensure_ascii=False))

    def test_empty_host_draft_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "markdown"):
            generate.apply_response(self.pid, "draft", {"markdown": ""})

    def test_host_context_rejects_unregistered_nested_fields(self):
        for payload in (
            {"constraints": {"api_key": "secret"}},
            {"product": {"name": "X", "credentials": {"token": "secret"}}},
            {"source": {"host": "kimi", "history": ["private"]}},
        ):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                host_context.normalize(payload)

    def test_audience_change_invalidates_only_affected_downstream_outputs(self):
        generate.apply_response(self.pid, "draft", {"markdown": "# T\n\n原文"})
        review.review_draft(self.pid, "D1")
        project = host_context.apply_to_project(self.pid, {"audience": "投资人"})
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        verdict = projects.read_json(self.pid, "reviews/R1.json", {})
        self.assertEqual("invalidated", draft["status"])
        self.assertEqual("invalidated", verdict["status"])
        self.assertEqual("host_context_changed", draft["invalidated_reason"])
        self.assertEqual("投资人", project["audience"])
        affected = project["invalidations"][-1]["affected"]
        self.assertIn("drafts/D1.json", affected)
        self.assertIn("reviews/R1.json", affected)
        self.assertIn("drafts/D1-wechat.json", affected)
        self.assertEqual("draft", agent.next_step(self.pid)["stage"])

    def test_platform_change_preserves_topic_and_outline_but_invalidates_draft(self):
        projects.write_json(self.pid, "topics.json", [{"id": "T1", "status": "proposed"}])
        projects.write_json(self.pid, "outlines/O1.json", {"id": "O1", "status": "confirmed"})
        generate.apply_response(self.pid, "draft", {"markdown": "# T\n\n原文"})
        project = host_context.apply_to_project(self.pid, {"primary_platform": "xiaohongshu"})
        self.assertEqual("invalidated", projects.read_json(self.pid, "drafts/D1.json", {})["status"])
        self.assertEqual("confirmed", projects.read_json(self.pid, "outlines/O1.json", {})["status"])
        self.assertEqual([{"id": "T1", "status": "proposed", "host_context_revision": 1}],
                         projects.read_json(self.pid, "topics.json", []))
        self.assertNotIn("topics.json", project["invalidations"][-1]["affected"])
        self.assertEqual("draft", agent.next_step(self.pid)["stage"])

    def test_mcp_exposes_the_same_host_context_and_semantic_submission(self):
        names = {tool["name"] for tool in mcp.TOOLS}
        self.assertIn("folovo_context", names)
        self.assertIn("folovo_apply", names)
        applied = mcp._call_tool("folovo_context", {
            "project": self.pid, "context": {"audience": "开发者",
                                             "source": {"host": "mcp-host"}}})
        self.assertFalse(applied["isError"])
        submitted = mcp._call_tool("folovo_apply", {
            "project": self.pid, "stage": "draft",
            "response": {"markdown": "# MCP\n\n宿主成稿",
                         "host_context_revision": projects.load_project(self.pid)["host_context_revision"]},
            "provenance": {"host": "mcp-host"},
        })
        self.assertFalse(submitted["isError"])
        self.assertEqual("review", agent.next_step(self.pid)["stage"])

    def test_v2_product_patch_persists_effective_context_and_reaches_prompt_pack(self):
        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [
                {"op": "patch", "path": "/product", "value": {
                    "name": "Product X", "description": "研究执行", "url": "https://x.example.com"}},
            ],
        })
        self.assertEqual(1, project["host_context_revision"])
        self.assertEqual("Product X", project["product"]["name"])
        self.assertEqual("研究执行", project["host_context"]["product"]["description"])
        pack = generate.prompt_pack(self.pid, "draft")
        self.assertEqual(1, pack["host_context_revision"])
        self.assertEqual("https://x.example.com", json.loads(pack["user"])["product"]["url"])

        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "patch", "path": "/product/name", "value": "Product Y"}],
        })
        self.assertEqual(2, project["host_context_revision"])
        self.assertEqual("Product Y", project["product"]["name"])
        self.assertEqual("研究执行", project["product"]["description"])
        self.assertEqual("https://x.example.com", project["product"]["url"])

    def test_v2_replace_remove_and_empty_string_are_effective_and_sequential(self):
        host_context.apply_to_project(self.pid, {
            "constraints": {"tone": "冷静", "angle_hint": "保留角度"},
            "urls": ["https://old.example.com/a", "https://old.example.com/b"],
        })
        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [
                {"op": "replace", "path": "/urls", "value": ["https://new.example.com"]},
                {"op": "patch", "path": "/constraints", "value": {"length": 900}},
                {"op": "remove", "path": "/constraints/tone"},
                {"op": "replace", "path": "/audience", "value": ""},
            ],
        })
        self.assertEqual(["https://new.example.com"], project["seed"]["urls"])
        self.assertEqual(900, project["constraints"]["length"])
        self.assertEqual("保留角度", project["constraints"]["angle_hint"])
        self.assertNotIn("tone", project["constraints"])
        self.assertEqual("", project["audience"])
        self.assertEqual("", project["host_context"]["audience"])

        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "remove", "path": "/urls"}],
        })
        self.assertEqual([], project["seed"]["urls"])
        self.assertEqual([], project["host_context"]["urls"])

    def test_v2_noop_does_not_increment_revision_or_invalidate_again(self):
        first = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/product/name", "value": "Product X"}],
        })
        revision = first["host_context_revision"]
        invalidations = list(first.get("invalidations") or [])
        second = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [
                {"op": "replace", "path": "/product/name", "value": "Product X"},
                {"op": "remove", "path": "/product/category"},
            ],
        })
        self.assertEqual(revision, second["host_context_revision"])
        self.assertEqual(invalidations, second.get("invalidations") or [])

    def test_v2_rejected_operation_does_not_partially_apply(self):
        original = host_context.apply_to_project(self.pid, {"product": {"name": "Original"}})
        with self.assertRaisesRegex(ValueError, "path"):
            host_context.apply_to_project(self.pid, {
                "schema": "folovo.host-context/2",
                "operations": [
                    {"op": "replace", "path": "/product/name", "value": "Changed"},
                    {"op": "replace", "path": "/product/credentials", "value": "secret"},
                ],
            })
        current = projects.load_project(self.pid)
        self.assertEqual("Original", current["product"]["name"])
        self.assertEqual(original["host_context_revision"], current["host_context_revision"])

    def test_legacy_same_value_is_a_noop(self):
        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/1", "audience": "技术读者"})
        self.assertEqual(0, project["host_context_revision"])

    def test_stale_host_response_is_rejected_until_it_matches_current_revision(self):
        old_pack = generate.prompt_pack(self.pid, "draft")
        host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/product/name", "value": "New product"}],
        })
        with self.assertRaisesRegex(ValueError, "revision"):
            generate.apply_response(self.pid, "draft", {
                "markdown": "旧上下文稿件", "host_context_revision": old_pack["host_context_revision"]})
        current = generate.prompt_pack(self.pid, "draft")
        draft = generate.apply_response(self.pid, "draft", {
            "markdown": "新上下文稿件", "host_context_revision": current["host_context_revision"]})
        self.assertEqual(current["host_context_revision"], draft["host_context_revision"])

    def test_old_host_response_without_revision_is_rejected_by_cli_and_mcp(self):
        response = Path(self.tmp.name) / "old-response.json"
        response.write_text(json.dumps({"markdown": "未带上下文档位的旧稿件"}), encoding="utf-8")
        host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/product/name", "value": "New product"}],
        })
        self.assertEqual(1, projects.load_project(self.pid)["host_context_revision"])
        self.assertEqual(2, cli.main(["apply", self.pid, "draft", "--file", str(response)]))
        with self.assertRaisesRegex(ValueError, "revision"):
            mcp._call_tool("folovo_apply", {
                "project": self.pid, "stage": "draft", "response": {"markdown": "MCP 旧稿件"}})
        self.assertFalse(projects.read_json(self.pid, "drafts/D1.json", {}))

    def test_cli_and_mcp_accept_the_same_v2_operations(self):
        path = Path(self.tmp.name) / "context-v2.json"
        path.write_text(json.dumps({
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/product/name", "value": "CLI product"}],
        }), encoding="utf-8")
        self.assertEqual(0, cli.main(["context", self.pid, "--file", str(path)]))
        self.assertEqual("CLI product", projects.load_project(self.pid)["product"]["name"])
        applied = mcp._call_tool("folovo_context", {
            "project": self.pid,
            "context": {"schema": "folovo.host-context/2", "operations": [
                {"op": "replace", "path": "/product/description", "value": ""}]},
        })
        self.assertFalse(applied["isError"])
        project = projects.load_project(self.pid)
        self.assertEqual("CLI product", project["product"]["name"])
        self.assertEqual("", project["product"]["description"])


if __name__ == "__main__":
    unittest.main()
