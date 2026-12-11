from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from folovo import agent, exporting, generate, host_context, ingest, intake, platforms, projects, research, review
from folovo.normalize import iso, now_utc
from tests.approval_support import approve


class ContentWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "某公司发布会翻车，用户想写事件复盘",
            seed_type="event",
            title="某公司发布会翻车",
        )
        self.pid = self.project["id"]
        items = []
        rows = [
            ("官方发布页", "公司于 2026 年 11 月发布 Product X，定价 99 美元/月，支持 3 个并发任务。", "https://example.com/official", "official", "official"),
            ("媒体报道 A", "发布会现场演示失败，观众反馈产品响应延迟超过 10 秒。", "https://media-a.example.com/report", "rss:media-a", "rss"),
            ("媒体报道 B", "公司回应称演示环境网络问题，正式版本延迟低于 2 秒。", "https://media-b.example.com/report", "rss:media-b", "rss"),
            ("社区讨论", "开发者认为定价偏高，迁移成本可能超过节省的费用。", "https://hn.example.com/item", "hn", "forum"),
            ("竞品定价", "竞品 Product Y 定价 59 美元/月，提供 5 个并发任务。", "https://competitor.example.com/pricing", "web", "web"),
        ]
        for index, (title, summary, url, source, kind) in enumerate(rows, start=1):
            items.append(
                {
                    "id": f"it{index}", "evidence_id": f"E{index:02d}",
                    "source": {"id": source, "name": source, "kind": kind, "lang": "zh", "weight": 1.0},
                    "title": title, "summary": summary, "url": url, "url_page": url,
                    "published_at": iso(now_utc()), "fetched_at": iso(now_utc()), "lang": "zh",
                    "category": "industry", "native": {}, "query": {}, "rank_score": 90 - index,
                    "cluster_id": "", "duplicate_of": None, "also_seen_in": [], "duplicate_count": 1,
                }
            )
        projects.write_jsonl(self.pid, "items.jsonl", items)
        facts = [
            {
                "fact_id": f"F{index:03d}", "statement": item["summary"], "evidence_ids": [f"E{index:02d}"],
                "source_id": item["source"]["id"], "source_url": item["url"], "source_title": item["title"],
                "status": "supported", "confidence": 0.8, "quote": item["summary"],
            }
            for index, item in enumerate(items, start=1)
        ]
        projects.write_jsonl(self.pid, "facts.jsonl", facts)
        projects.write_json(self.pid, "entities.json", [{"entity_id": "ENT01", "name": "Product X", "type": "product", "aliases": []}])
        projects.write_json(
            self.pid,
            "coverage.json",
            {
                "project_id": self.pid, "items": 5, "facts": 5, "independent_sources": 5,
                "official_sources": 1, "seed_sources": 0, "by_source": {}, "by_category": {},
                "gaps": ["缺少真实迁移案例"], "verdict": "PASS_WITH_GAP",
            },
        )

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def test_seed_detection_and_title(self) -> None:
        self.assertEqual(ingest.detect_seed_type("某公司发布会翻车"), "event")
        self.assertEqual(ingest.detect_seed_type("https://example.com/a"), "article")
        self.assertEqual(ingest.detect_seed_type("随便说点什么"), "unknown")
        self.assertEqual(ingest.seed_title("具身智能最近很火，想写一篇行业分析"), "具身智能")
        self.assertEqual(ingest.seed_title("AI 眼镜市场最近很热，我想写一篇分析"), "AI 眼镜市场")

    def test_intake_defaults_and_task_card(self) -> None:
        questions = intake.next_questions(self.project)
        self.assertTrue(any(card["id"] == "q_platform" for card in questions))
        project = intake.apply_defaults(self.pid)
        self.assertEqual(project["intake"]["status"], "ready")
        card = intake.confirm_task(self.pid)
        self.assertEqual(card["status"], "ready")
        self.assertEqual(card["platform"], "wechat")

    def test_end_to_end_content_chain(self) -> None:
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=5, use_model=False)
        self.assertGreaterEqual(len(topics), 3)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, sections=5, use_model=False)
        self.assertGreaterEqual(len(outline["sections"]), 3)
        generate.confirm_outline(self.pid, outline["id"])
        result = generate.generate_draft(self.pid, platforms=["wechat", "xiaohongshu"], use_model=False)
        self.assertTrue(result["draft"]["markdown"])
        self.assertTrue(result["variants"])
        quality = review.review_draft(self.pid, "D1")
        self.assertIn(quality["verdict"], ("PASS", "PASS_WITH_GAP"))
        approve(self.pid, "D1")
        exported = review.export_draft(self.pid, "D1", platform="wechat")
        self.assertTrue(Path(exported["path"]).exists())
        html = exporting.export_html(self.pid, "D1", platform="wechat")
        self.assertTrue(Path(html["path"]).exists())
        self.assertIn("<html", Path(html["path"]).read_text(encoding="utf-8").lower())
        package = exporting.export_r2p(self.pid, "D1", out=str(Path(self.tmp.name) / "r2p-package"))
        self.assertTrue((Path(package["package"]) / "draft.md").exists())
        self.assertTrue((Path(package["package"]) / "evidence.jsonl").exists())

    def test_article_path_does_not_import_the_delivery_state_machine(self) -> None:
        import subprocess
        import sys

        code = "import sys; import folovo.agent; print('folovo.delivery' in sys.modules)"
        out = subprocess.check_output([sys.executable, "-c", code], text=True)
        self.assertEqual("False", out.strip())

    def test_content_events_carry_one_task_identity(self) -> None:
        task_id = projects.content_task_id(self.pid)
        self.assertTrue(task_id.startswith("ct_"))
        self.assertNotEqual(self.pid, task_id)
        self.assertEqual(task_id, projects.content_task_id(self.pid))
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        captured = []
        original = generate._telemetry.emit

        def capture(event_type, **kwargs):
            captured.append((event_type, kwargs))
            return {"recorded": True}

        generate._telemetry.emit = capture
        try:
            topics = generate.generate_topics(self.pid, count=3, use_model=False)
            generate.select_topic(self.pid, topics[0]["id"])
        finally:
            generate._telemetry.emit = original
        self.assertTrue(captured)
        for _event_type, kwargs in captured:
            self.assertEqual(task_id, kwargs.get("task_id"))

    def test_model_api_path(self) -> None:
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                topics = {
                    "topics": [
                        {"title": "Model topic 1", "thesis": "T1", "angle": "A1", "why_now": "N1", "evidence_ids": ["E01"], "gaps": [], "risk": [], "score": 80},
                        {"title": "Model topic 2", "thesis": "T2", "angle": "A2", "why_now": "N2", "evidence_ids": ["E01"], "gaps": [], "risk": [], "score": 78},
                        {"title": "Model topic 3", "thesis": "T3", "angle": "A3", "why_now": "N3", "evidence_ids": ["E01"], "gaps": [], "risk": [], "score": 76},
                    ]
                }
                body = json.dumps({"choices": [{"message": {"content": json.dumps(topics)}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        keys = ["FOLOVO_MODEL_BASE_URL", "FOLOVO_MODEL_API_KEY", "FOLOVO_MODEL_NAME"]
        old = {key: os.environ.get(key) for key in keys}
        try:
            os.environ["FOLOVO_MODEL_BASE_URL"] = f"http://127.0.0.1:{server.server_port}/v1"
            os.environ["FOLOVO_MODEL_API_KEY"] = "test"
            os.environ["FOLOVO_MODEL_NAME"] = "test"
            topics = generate.generate_topics(self.pid, count=3, use_model=True)
            self.assertEqual(topics[0]["title"], "Model topic 1")
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            server.shutdown()
            server.server_close()

    def test_direct_polish_generates_from_original_without_outline(self) -> None:
        project = projects.load_project(self.pid)
        project["intent"] = "polish"
        project["intake"] = {"status": "confirmed"}
        projects.save_project(project)
        result = generate.generate_draft(self.pid, platforms=["newsletter"], use_model=False)
        self.assertIn("某公司发布会翻车", result["draft"]["markdown"])
        self.assertEqual("polish", result["draft"]["mode"])

    def test_next_state_machine(self) -> None:
        step = agent.next_step(self.pid)
        self.assertEqual(step["stage"], "intake")
        self.assertEqual(step["next_tool"], "folovo_draft")
        self.assertEqual(step["next_args"], {"action": "answer"})
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        self.assertEqual(agent.next_step(self.pid)["stage"], "topics")
        topics = generate.generate_topics(self.pid, count=3, use_model=False)
        self.assertEqual(agent.next_step(self.pid)["stage"], "select_topic")
        generate.select_topic(self.pid, topics[0]["id"])
        self.assertEqual(agent.next_step(self.pid)["stage"], "outline")
        outline = generate.generate_outline(self.pid, sections=5, use_model=False)
        self.assertEqual(agent.next_step(self.pid)["stage"], "confirm_outline")
        generate.confirm_outline(self.pid, outline["id"])
        self.assertEqual(agent.next_step(self.pid)["stage"], "draft")
        generate.generate_draft(self.pid, platforms=["wechat"], use_model=False)
        self.assertEqual(agent.next_step(self.pid)["stage"], "review")
        review.review_draft(self.pid, "D1")
        step = agent.next_step(self.pid)
        self.assertIn(step["stage"], ("approve", "revise"))
        if step["stage"] == "approve":
            approve(self.pid, "D1")
            self.assertEqual(agent.next_step(self.pid)["stage"], "export")
            review.export_draft(self.pid, "D1", platform="wechat")
            self.assertEqual(agent.next_step(self.pid)["stage"], "done")

    def test_host_open_actions_keep_guided_workflow_and_add_recommendations(self) -> None:
        step = agent.next_step(self.pid)
        self.assertEqual("intake", step["stage"])
        self.assertEqual("folovo_draft", step["next_tool"])
        self.assertEqual({"action": "answer"}, step["next_args"])
        self.assertEqual("in_progress", step["state"])
        self.assertTrue(step["recommended_actions"])
        intake.apply_defaults(self.pid)
        step = agent.next_step(self.pid)
        self.assertEqual("task_card", step["stage"])
        self.assertIn("confirm_task", step["required_user_decisions"])
        intake.confirm_task(self.pid)
        step = agent.next_step(self.pid)
        self.assertEqual("topics", step["stage"])
        self.assertTrue(any(item["type"] == "host_reasoning"
                            for item in step["recommended_actions"]))
        fresh = projects.create_project("宿主搜索测试", seed_type="text")
        intake.apply_defaults(fresh["id"])
        intake.confirm_task(fresh["id"])
        step = agent.next_step(fresh["id"])
        self.assertEqual("research", step["stage"])
        self.assertTrue(any(item["type"] == "host_search"
                            for item in step["recommended_actions"]))

    def test_host_context_fills_fields_and_avoids_reasking(self) -> None:
        project = projects.create_project(
            "宿主上下文测试", seed_type="text",
            host_context={
                "schema": "folovo.host-context/1",
                "title": "具身智能周报",
                "primary_platform": "xiaohongshu",
                "audience": "机器人开发者",
                "constraints": {"length": 800, "format": "analysis"},
                "urls": ["https://example.com/a"],
                "source": {"host": "codex", "session": "s1"},
            })
        self.assertEqual("具身智能周报", project["title"])
        self.assertEqual("xiaohongshu", project["primary_platform"])
        self.assertEqual(800, project["constraints"]["length"])
        self.assertEqual("codex", project["host_context"]["source"]["host"])
        intake.apply_defaults(project["id"])
        card = intake.build_task_card(projects.load_project(project["id"]))
        self.assertEqual("xiaohongshu", card["platform"])
        self.assertEqual("机器人开发者", card["audience"])

    def test_host_context_rejects_unknown_schema(self) -> None:
        project = projects.create_project("x", seed_type="text")
        with self.assertRaises(ValueError):
            host_context.apply_to_project(project["id"], {"schema": "wrong/1"})

    def test_host_submission_records_provenance(self) -> None:
        generate.apply_response(
            self.pid, "seed_analyze",
            {"entities": [{"name": "X"}], "claims": [], "questions": [], "queries": []},
            provenance={"host": "codex", "model": "gpt-5", "session": "s1"})
        project = projects.load_project(self.pid)
        submission = project["host_submissions"][-1]
        self.assertEqual("seed_analyze", submission["stage"])
        self.assertEqual("codex", submission["host"])
        self.assertEqual("gpt-5", submission["model"])
        self.assertTrue(submission["payload_sha256"].startswith("sha256:"))

    def test_search_plan_and_add_sources(self) -> None:
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        plan = research.search_plan(self.pid)
        self.assertTrue(plan["queries"])
        self.assertIn("host", plan["instructions"].lower())
        article = {
            "url": "https://host-search.example.com/a",
            "title": "Host search source",
            "summary": "Host search found a fact: the product costs 10 USD.",
            "text": "Host search found a fact: the product costs 10 USD.",
            "author": None,
            "published_at": None,
            "content_hash": "sha1:host-search",
            "fetched_at": iso(now_utc()),
        }
        from unittest.mock import patch
        with patch("folovo.research.fetch_article", return_value=article):
            result = research.add_sources(self.pid, ["https://host-search.example.com/a"])
        self.assertEqual(result["added"], 1)
        self.assertGreater(result["coverage"]["items"], 5)

    def test_platform_fit_and_xhs_tags(self) -> None:
        markdown = "# 标题\n\n" + "这是一个很长的段落。" * 40 + "\n\n#AI #科技 #产品"
        result = platforms.fit(markdown, "xiaohongshu")
        self.assertIn(result["verdict"], ("PASS", "PASS_WITH_GAP", "FAIL"))
        adapted = platforms.adapt_fallback("# 标题\n\n正文。", "xiaohongshu", {}, ["AI", "科技", "产品"])
        self.assertGreaterEqual(adapted.count("#"), 3)

    def test_review_rejects_missing_citation(self) -> None:
        projects.write_json(
            self.pid,
            "drafts/D1.json",
            {
                "id": "D1", "project_id": self.pid, "outline_id": "O1", "platform": "wechat",
                "canonical": True, "markdown": "# 标题\n\n公司 2026 年收入增长 30%[E99]。", "citations": {},
                "claim_ledger": [], "word_count": 20, "status": "draft_ready",
            },
        )
        quality = review.review_draft(self.pid, "D1")
        self.assertEqual(quality["verdict"], "FAIL")

    def test_evidence_gate_blocks_topics_until_accepted(self) -> None:
        pid = "gate-check"
        projects.create_project("一条证据就想写稿", seed_type="text", project_id=pid)
        project = projects.load_project(pid)
        project["intake"] = {"status": "confirmed"}
        projects.save_project(project)
        projects.write_jsonl(pid, "items.jsonl", [{
            "id": "E01", "evidence_id": "E01", "title": "弱证据", "url": "https://example.com/a",
            "summary": "只有一条", "source": {"id": "web", "name": "网页", "kind": "web_article"},
        }])
        projects.write_json(pid, "coverage.json", {
            "items": 1, "facts": 1, "independent_sources": 1, "official_sources": 0, "seed_sources": 0, "gaps": ["证据不足"],
        })
        step = agent.next_step(pid)
        self.assertEqual(step["stage"], "research")
        self.assertEqual(step["next_tool"], "folovo_research")
        self.assertEqual(step["next_args"], {"action": "search_plan"})
        self.assertTrue(step["gaps"])
        self.assertIn("accept-gap", step["escape_command"])
        with self.assertRaises(ValueError):
            generate.generate_topics(pid, count=3, use_model=False)
        with self.assertRaises(ValueError):
            generate.apply_response(pid, "topics", {"topics": [{"title": "t1"}, {"title": "t2"}, {"title": "t3"}]})
        accepted = research.accept_gap(pid, note="内部快速验证")
        self.assertTrue(accepted["accepted"])
        step = agent.next_step(pid)
        self.assertEqual(step["stage"], "topics")
        self.assertTrue(step.get("accepted_gaps"))

    def test_official_source_unblocks_company_gate(self) -> None:
        from unittest.mock import patch

        pid = "official-check"
        projects.create_project("某公司新品发布", seed_type="company", project_id=pid)
        project = projects.load_project(pid)
        project["intake"] = {"status": "confirmed"}
        projects.save_project(project)
        items = []
        for index, host in enumerate(("a.example.com", "b.example.com", "c.example.com", "d.example.com"), start=1):
            items.append({
                "id": f"it{index}", "evidence_id": f"E{index:02d}", "title": f"报道 {index}",
                "url": f"https://{host}/story", "summary": f"背景 {index}",
                "source": {"id": "web", "name": "网页", "kind": "web_article"},
            })
        projects.write_jsonl(pid, "items.jsonl", items)
        projects.write_jsonl(pid, "facts.jsonl", [])
        projects.write_json(pid, "coverage.json", research.coverage(pid))
        gate = research.gate(pid)
        self.assertTrue(gate["blocked"])
        self.assertIn("官方", " ".join(gate["blockers"]))
        article = {
            "url": "https://corp.example.com/press", "title": "官方公告", "summary": "官方发布新品",
            "text": "公司于 2026 年发布新品，定价 999 美元。", "author": None, "published_at": None,
            "content_hash": "sha1:official-press", "fetched_at": iso(now_utc()),
        }
        with patch("folovo.research.fetch_article", return_value=article):
            result = research.add_sources(pid, ["https://corp.example.com/press"], kind="official")
        self.assertEqual(result["added"], 1)
        gate = research.gate(pid)
        self.assertFalse(gate["blocked"])
        self.assertEqual(gate["official_sources"], 1)

    def test_search_queries_are_short(self) -> None:
        queries = ingest.seed_queries("AI 编程 Agent 从代码补全走向接管任务，开发者的角色会怎么变？", "text", [])
        self.assertEqual(queries[0], "AI 编程 Agent")
        self.assertTrue(all(len(query) <= 24 for query in queries))
        self.assertFalse(any("会怎么变" in query for query in queries))
        robot = ingest.seed_queries("人形机器人开始量产，2026 年是不是商业化拐点？", "text", [])
        self.assertEqual(robot[0], "人形机器人量产")

    def test_number_check_uses_full_excerpt(self) -> None:
        pid = "number-check"
        projects.create_project("数字校验", seed_type="text", project_id=pid)
        projects.write_jsonl(pid, "items.jsonl", [
            {
                "id": "E01", "evidence_id": "E01", "title": "出货量报告",
                "url": "https://a.example.com/report", "summary": "摘要不含关键数字",
                "content_excerpt": "2025 年国内出货量预计达到 1.8 万台，较 2024 年增长超过 650%。",
                "source": {"id": "web", "name": "网页", "kind": "web_article"},
            },
            {
                "id": "E02", "evidence_id": "E02", "title": "另一来源",
                "url": "https://b.example.com/report", "summary": "背景",
                "source": {"id": "rss", "name": "RSS", "kind": "rss"},
            },
        ])
        projects.write_jsonl(pid, "facts.jsonl", [])
        projects.write_json(pid, "coverage.json", {
            "items": 2, "facts": 0, "independent_sources": 2, "official_sources": 0, "seed_sources": 0, "gaps": [],
        })
        base = {
            "id": "D1", "project_id": pid, "outline_id": "O1", "platform": "wechat",
            "canonical": True, "citations": {}, "claim_ledger": [], "word_count": 40, "status": "draft_ready",
        }
        projects.write_json(pid, "drafts/D1.json", dict(base, markdown="# 标题\n\n2025 年出货量达到 1.8 万台，同比增长 650%[E01]。2026 年继续增长[E01]。"))
        quality = review.review_draft(pid, "D1")
        self.assertEqual(quality["checks"]["number_issues"], 0)
        self.assertEqual(quality["checks"]["number_checked"], 2)
        projects.write_json(pid, "drafts/D1.json", dict(base, markdown="# 标题\n\n出货量达到 3.2 万台[E01]。"))
        quality = review.review_draft(pid, "D1")
        self.assertEqual(quality["checks"]["number_issues"], 1)
        self.assertIn("全文", quality["number_examples"][0])

    def test_platform_hard_limits(self) -> None:
        long_xhs = "# 标题\n\n" + ("这是一段话。" * 150) + "\n\n#AI #科技 #产品"
        result = platforms.fit(long_xhs, "xiaohongshu")
        self.assertEqual(result["verdict"], "FAIL")
        self.assertTrue(any("上限" in issue for issue in result["issues"]))
        wechat = "# 标题\n\n" + ("事实陈述[E01]。" * 300)
        ok = platforms.fit(wechat, "wechat")
        self.assertNotEqual(ok["verdict"], "FAIL")

    def test_product_change_invalidates_from_topics_and_clears_stale_approval(self) -> None:
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=3, use_model=False)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, use_model=False)
        generate.confirm_outline(self.pid, outline["id"])
        generate.generate_draft(self.pid, platforms=["wechat"], use_model=False)
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")

        project = host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/product/name", "value": "Product Y"}],
        })
        self.assertTrue(all(item["status"] == "invalidated"
                            for item in projects.read_json(self.pid, "topics.json", [])))
        self.assertEqual("invalidated", projects.read_json(self.pid, "outlines/O1.json", {})["status"])
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        self.assertEqual("invalidated", draft["status"])
        self.assertNotIn("approved_review", draft)
        with self.assertRaisesRegex(ValueError, "失效"):
            generate.select_topic(self.pid, topics[0]["id"])
        with self.assertRaisesRegex(ValueError, "失效"):
            generate.confirm_outline(self.pid, outline["id"])
        self.assertEqual("topics", agent.next_step(self.pid)["stage"])
        self.assertEqual(1, project["host_context_revision"])

    def _approved_chain(self):
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        topics = generate.generate_topics(self.pid, count=3, use_model=False)
        generate.select_topic(self.pid, topics[0]["id"])
        outline = generate.generate_outline(self.pid, use_model=False)
        generate.confirm_outline(self.pid, outline["id"])
        generate.generate_draft(self.pid, platforms=["wechat"], use_model=False)
        review.review_draft(self.pid, "D1")
        approve(self.pid, "D1")
        return topics, outline

    def test_length_change_preserves_topics_but_regenerates_outline_and_downstream(self) -> None:
        topics, outline = self._approved_chain()
        host_context.apply_to_project(self.pid, {
            "schema": "folovo.host-context/2",
            "operations": [{"op": "replace", "path": "/constraints/length", "value": 1200}],
        })
        self.assertEqual("selected", projects.read_json(self.pid, "topics.json", [])[0]["status"])
        self.assertEqual("invalidated", projects.read_json(self.pid, "outlines/O1.json", {})["status"])
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        self.assertEqual("invalidated", draft["status"])
        self.assertNotIn("approved_review", draft)
        self.assertEqual("outline", agent.next_step(self.pid)["stage"])

    def test_format_and_angle_changes_regenerate_from_topics(self) -> None:
        for path, value in (("/constraints/format", "review"),
                            ("/constraints/angle_hint", "新的论证角度")):
            with self.subTest(path=path):
                self._approved_chain()
                host_context.apply_to_project(self.pid, {
                    "schema": "folovo.host-context/2",
                    "operations": [{"op": "replace", "path": path, "value": value}],
                })
                self.assertTrue(all(item["status"] == "invalidated"
                                    for item in projects.read_json(self.pid, "topics.json", [])))
                self.assertEqual("invalidated", projects.read_json(self.pid, "outlines/O1.json", {})["status"])
                self.assertNotIn("approved_review", projects.read_json(self.pid, "drafts/D1.json", {}))
                self.assertEqual("topics", agent.next_step(self.pid)["stage"])

    def test_adapt_fallback_uses_profile_max_not_hardcoded_700(self) -> None:
        body = "这是一段用于测试小红书长度上限的正文。" * 40
        adapted = platforms.adapt_fallback(f"# 标题\n\n{body}", "xiaohongshu", {}, ["AI"])
        self.assertNotIn("…", adapted)
        longer = "这是一段用于测试小红书长度上限的正文。" * 60
        adapted = platforms.adapt_fallback(f"# 标题\n\n{longer}", "xiaohongshu", {}, ["AI"])
        self.assertIn("…", adapted)


if __name__ == "__main__":
    unittest.main()
