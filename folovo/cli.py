from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, agent, approval, deck, delivery, exporting, generate, ingest, intake, models, platforms, projects, research, review as review_mod, routing, store
from .cache import fetch_cached
from .feeds import describe as describe_feeds, profile_feeds
from .pipeline import latest_run, load_run, run_sweep
from .sources import FEEDS, SOURCE_REGISTRY, fetch_all, resolve_sources

def _print_sweep(result: Dict[str, Any], quiet: bool = False) -> None:
    manifest = result.get("manifest", {})
    counts = manifest.get("counts", {})
    print(f"扫描完成：{counts.get('returned', 0)} 条（原始 {counts.get('raw', 0)}，去重后 {counts.get('deduped', 0)}）")
    print(f"中文：{counts.get('zh', 0)} 条；多源共同报道：{counts.get('clusters', 0)} 组")
    print(f"运行目录：{result['run_dir']}")
    print(f"简报：{result['run_dir']}/brief.md")
    db = manifest.get("db", {})
    if db.get("recorded"):
        print(f"数据库：{db.get('path')}（已记录 {db.get('items', 0)} 条）")
    elif db.get("error"):
        print(f"数据库：写入失败（{db['error']}）")
    if quiet:
        return
    print("\nTop:")
    for index, item in enumerate(result.get("items", [])[:10], start=1):
        source = (item.get("source") or {}).get("name", "")
        print(f"{index:>2}. [{item.get('rank_score', 0):>6}] {item.get('title', '')} — {source}")


def cmd_sweep(args: argparse.Namespace) -> int:
    try:
        result = run_sweep(
            query=args.query,
            days=args.days,
            limit=args.limit,
            sources=args.sources,
            en_query=args.en,
            feeds=args.feed,
            half_life=args.half_life,
            per_source=args.per_source,
            profiles=args.profile,
            db_path=args.db,
            write_db=not args.no_db,
            out=args.out,
        )
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    _print_sweep(result, quiet=args.quiet)
    return 0


def cmd_sources(_: argparse.Namespace) -> int:
    print("信源：")
    for source_id, row in SOURCE_REGISTRY.items():
        print(f"  {source_id:<8} {row['name']:<16} {row['kind']:<12} 权重 {row['weight']}")
        print(f"           {row['description']}")
    print("\n默认 RSS：")
    for feed in FEEDS:
        print(f"  {feed['id']:<14} {feed['name']:<14} {feed['url']}")
    print("\n自定义：sweep ... --feed https://example.com/feed.xml")
    print("Feed profile：sweep ... --profile rsshub,wechat（详情见 folovo feeds）")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .offline_doctor import offline_requested as _off_req, run_offline_doctor as _off_run
    if _off_req(args): return _off_run(args)
    selected = resolve_sources(args.sources, args.days)
    print(f"doctor：query={args.query!r}，sources={','.join(selected)}")
    feed_items = profile_feeds(args.profile) if args.profile else None
    results = fetch_all(
        terms=[args.query],
        days=args.days,
        limit=args.limit,
        sources=selected,
        en_query=args.en,
        feeds=feed_items,
        per_source=args.limit,
    )
    print(f"\n{'信源':<20} {'状态':<8} {'条目':>4} {'耗时':>8}  说明")
    print("-" * 88)
    for result in results:
        row = SOURCE_REGISTRY.get(result.source_id, {})
        name = row.get("name", result.source_id)
        if result.error:
            status = "失败"
        elif result.items:
            status = "OK"
        else:
            status = "无命中"
        note = result.error or "；".join(result.warnings[:2]) or ""
        print(f"{name:<20} {status:<8} {len(result.items):>4} {result.elapsed_ms:>6}ms  {note[:48]}")
    return 0 if any(result.items for result in results) else 1


def cmd_story(args: argparse.Namespace) -> int:
    url = f"https://aihot.news/api/v1/stories/{args.public_id}"
    resp = fetch_cached(url, ttl_seconds=600)
    if resp.status != 200:
        print(f"错误：{resp.error or resp.status}", file=sys.stderr)
        return 1
    try:
        payload = resp.json()
    except ValueError:
        print("错误：返回不是 JSON", file=sys.stderr)
        return 1
    story = (payload or {}).get("story") or {}
    print(f"# {story.get('title', '')}\n")
    print(f"- 状态：{story.get('status')}")
    print(f"- 独立来源：{story.get('sourceCount')}；报道数：{story.get('reportCount')}")
    print(f"- 首次报道：{story.get('firstReportAt')}；最新：{story.get('latestAt')}")
    print(f"- 站内：{(story.get('links') or {}).get('aihot', '')}")
    print(f"\n## 综述\n\n{story.get('digest', '')}\n")
    print("## 报道时间线\n")
    for report in story.get("reports", []):
        source = (report.get("source") or {}).get("name", "")
        print(f"- {report.get('publishedAt', '')} · {source} · {report.get('title', '')}")
        if report.get("links", {}).get("original"):
            print(f"  {report['links']['original']}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    run_dir = args.run or latest_run(args.runs)
    if not run_dir:
        print(f"错误：{args.runs} 下没有运行记录", file=sys.stderr)
        return 1
    data = load_run(run_dir)
    if args.json:
        print(json.dumps(data.get("manifest", {}), ensure_ascii=False, indent=2))
        return 0
    print(f"运行目录：{run_dir}\n")
    lines = data.get("brief", "").splitlines()
    print("\n".join(lines[: args.lines]))
    return 0



def cmd_feeds(args: argparse.Namespace) -> int:
    data = describe_feeds()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"RSSHub 实例：{data['rsshub_base']}")
    print("  环境变量 RSSHUB_BASE 可覆盖；公共实例可能限流，建议自建。\n")
    for feed in data.get("rsshub_routes", []):
        status = feed.get("status") or "untested"
        print(f"  [{status:<8}] {feed['name']:<24} {feed['url']}")
    print(f"\n本地 feeds：{data.get('config_path') or '未配置'}")
    for feed in data.get("local_feeds", []):
        print(f"  [{feed.get('kind', 'local'):<8}] {feed['name']:<24} {feed['url']}")
    print(f"\n{data.get('usage', '')}")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    rows = store.history(db_path=args.db, query=args.query, days=args.days, limit=args.limit)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(f"{'运行时间':<24} {'查询':<18} {'条目':>4}  运行目录")
    for row in rows:
        print(f"{row.get('created_at', ''):<24} {row.get('query', ''):<18} {row.get('item_count', 0):>4}  {row.get('run_dir', '')}")
    if not rows:
        print("（没有记录）")
    return 0


def cmd_trend(args: argparse.Namespace) -> int:
    rows = store.trend(query=args.query, db_path=args.db, days=args.days)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(f"{'日期':<12} {'看到':>4} {'新增':>4}")
    for row in rows:
        print(f"{row['day']:<12} {row['seen']:>4} {row['new']:>4}")
    if not rows:
        print("（没有记录；先跑几次 sweep，并确认使用同一个 --db）")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    items = store.export_items(db_path=args.db, query=args.query, since=args.since)
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"已导出 {len(items)} 条到 {out}")
    return 0


def _print_questions(cards: List[Dict[str, Any]]) -> None:
    if not cards:
        print("没有待回答的问题；用 task-card / confirm-task 进入下一步。")
        return
    for index, card in enumerate(cards, start=1):
        print(f"{index}. [{card.get('id')}] {card.get('question')}")
        print(f"   为什么问：{card.get('why')}")
        options = card.get("options") or []
        if options:
            labels = "；".join(f"{option.get('value')}={option.get('label')}" for option in options)
            print(f"   选项：{labels}")
        print(f"   默认：{card.get('default')}" + ("（可跳过）" if card.get("allow_skip") else ""))
        print("")


def _print_topics(topics: List[Dict[str, Any]]) -> None:
    for topic in topics:
        print(f"[{topic.get('id')}] {topic.get('title')}   score={topic.get('score')}")
        print(f"  论点：{topic.get('thesis')}")
        print(f"  角度：{topic.get('angle')}｜证据：{', '.join(topic.get('evidence_ids', []))}")
        if topic.get("gaps"):
            print(f"  缺口：{'；'.join(topic.get('gaps', []))}")
        print("")


def _print_outline(outline: Dict[str, Any]) -> None:
    print(f"[{outline.get('id')}] {outline.get('title')}")
    for index, section in enumerate(outline.get("sections", []), start=1):
        print(f"  {index}. {section.get('heading')}（{section.get('word_target')} 字）")
        print(f"     目的：{section.get('purpose')}")
        print(f"     证据：{', '.join(section.get('evidence_ids', []))}")
        for point in section.get("key_points", []):
            print(f"     - {point}")
    if outline.get("open_questions"):
        print(f"  未决：{'；'.join(outline.get('open_questions', []))}")


def cmd_start(args: argparse.Namespace) -> int:
    source = args.url or args.input
    seed_article = None
    urls: List[str] = []
    if args.file:
        seed_article = ingest.read_file(args.file)
        source = seed_article.get("text", "") or args.file
        urls = [args.file]
    elif source and re.match(r"^https?://", source, re.I):
        seed_article = ingest.fetch_article(source)
        source = seed_article.get("text", "") or source
        urls = [args.url or args.input]
    seed_type = ingest.detect_seed_type(source, urls, args.type)
    title = (seed_article or {}).get("title") or ingest.seed_title(source, urls[0] if urls else None)
    project = projects.create_project(
        source,
        seed_type=seed_type,
        title=title,
        project_id=args.project,
        platform=args.platform,
        audience=args.audience,
        length=args.length,
        urls=urls,
        seed_article=seed_article,
        intent=getattr(args, "intent", "") or None,
    )
    if args.defaults:
        project = intake.apply_defaults(project["id"])
        intake.confirm_task(project["id"])
        project = projects.load_project(project["id"])
    cards = intake.next_questions(project)
    card = intake.build_task_card(project)
    if args.json:
        print(json.dumps({"project": project, "questions": cards, "task_card": card}, ensure_ascii=False, indent=2))
    else:
        print(f"项目：{project['id']}")
        print(f"标题：{project['title']}")
        print(f"种子类型：{project['seed_type']}")
        plan = project.get("production_plan") or {}
        if plan:
            print(f"生产意图：{plan.get('label')}（{project.get('intent')}，{plan.get('weight')}）"
                  f"｜演示稿默认档：{plan.get('deck_tier')}")
        if cards:
            print("\n先回答下面几个问题（一次最多 3 个）：\n")
            _print_questions(cards)
            print("回答：folovo answer <project> <question_id> --value <value>")
        elif (project.get("intake") or {}).get("status") == "confirmed" or project.get("status") == "researching":
            print("\n任务卡已确认。下一步：folovo research " + project["id"] + " --preview")
        else:
            print("\n任务卡已就绪：folovo task-card <project>")
    return 0


def cmd_compile_pack(args: argparse.Namespace) -> int:
    from .compile_pack import compile_pack as _compile_pack
    draft_text = Path(args.draft_file).read_text(encoding="utf-8") if args.draft_file else ""
    sources = json.loads(Path(args.sources_file).read_text(encoding="utf-8")) if args.sources_file else []
    res = _compile_pack(
        prompt=args.prompt,
        draft_text=draft_text,
        sources=sources if isinstance(sources, list) else sources.get("sources", []),
        allowed_domains=args.allow_domain,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"compile-pack: {res['status']} intent={res['intent']} formal_ready={res['formal_ready']}")
    return 0 if res["status"] != "FAIL" else 1


def cmd_route(args: argparse.Namespace) -> int:
    if args.project:
        project = projects.load_project(args.project)
        payload = routing.summary(project)
    else:
        decision = routing.classify(args.text, seed_type=args.seed_type)
        chosen = routing.plan(decision["intent"])
        payload = {
            "schema": routing.SCHEMA,
            "intent": chosen["intent"],
            "label": chosen["label"],
            "weight": chosen["weight"],
            "summary": chosen["summary"],
            "required_stages": chosen["required_stages"],
            "optional_stages": chosen["optional_stages"],
            "deck_tier": chosen["deck_tier"],
            "effort": chosen["effort"],
            "notes": chosen["notes"],
            "thresholds": {
                "min_external_items": chosen["evidence"]["min_external_items"],
                "min_independent_sources": chosen["evidence"]["min_independent_sources"],
                "official_required": chosen["evidence"]["official_required"],
            },
            "decision": decision,
            "boundary": routing.BOUNDARY,
        }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"意图：{payload['label']}（{payload['intent']}，{payload['weight']}，{payload.get('effort', '')}）")
    print(f"做法：{payload.get('summary', '')}")
    limits = payload.get("thresholds") or {}
    print(f"证据下限：外部 {limits.get('min_external_items')} 条 / 独立来源 "
          f"{limits.get('min_independent_sources')} 个 / 官方来源 {limits.get('official_required')}")
    print(f"必做阶段：{' → '.join(payload.get('required_stages') or [])}")
    if payload.get("optional_stages"):
        print(f"可跳过：{' / '.join(payload['optional_stages'])}")
    print(f"演示稿默认档：{payload.get('deck_tier')}")
    decision = payload.get("decision") or {}
    for reason in decision.get("reasons") or []:
        print(f"  · {reason}")
    print(f"边界：{payload.get('boundary', '')}")
    return 0



def cmd_profile(args: argparse.Namespace) -> int:
    from . import profile

    payload = profile.detect()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("安装配置：%s（可用 %s）" % (payload["profile"], ", ".join(payload["profiles"])))
        print("共享审查：%s；My Taste 资产：%s"
              % ("可用" if payload["shared_review"] else "缺失",
                 payload["my_taste_home"] or "缺失"))
        for item in payload["missing"]:
            print("  · %s：%s" % (item["capability"], item["install"]))
        print(f"边界：{payload['boundary']}")
    if args.require and not profile.meets(args.require, payload):
        print("未达到要求的安装配置：%s；请运行 %s"
              % (args.require, " ".join(profile.command(args.require))), file=sys.stderr)
        return 1
    return 0



def cmd_watch(args: argparse.Namespace) -> int:
    from . import watch

    if args.watch_action == "create":
        row = watch.create(args.project, interval_hours=args.interval_hours, by=args.by)
    elif args.watch_action == "status":
        row = watch.status(args.project, now=args.now)
    elif args.watch_action == "run":
        row = {"runs": watch.run(args.project, now=args.now)}
    elif args.watch_action in ("pause", "resume"):
        row = watch.pause(args.project, paused=args.watch_action == "pause")
    else:
        raise ValueError("unknown watch action")
    print(json.dumps(row, ensure_ascii=False, indent=2) if args.json else row)
    return 0

def cmd_mode(args: argparse.Namespace) -> int:
    from . import modes

    policy = modes.apply(args.project, args.mode or "")
    if args.json:
        print(json.dumps(policy, ensure_ascii=False, indent=2))
    else:
        print(f"{args.project} 的模式：{policy['mode']}")
        print(policy["note"])
    return 0

def cmd_capabilities(args: argparse.Namespace) -> int:
    from . import capability_log

    payload = capability_log.report(limit=args.limit)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if not payload.get("enabled"):
        print("能力使用日志不可用：" + str(payload.get("reason") or ""))
        print("这本身不是失败：Folovo 仍按本地实现运行，只是没有留下接线记录。")
        return 0
    summary = payload.get("summary") or {}
    print(f"记录文件：{payload['path']}")
    print(f"共 {summary.get('total', 0)} 条；回退 {summary.get('fallbacks', 0)} 条")
    by_status = summary.get("by_status") or {}
    if by_status:
        print("按状态：" + "，".join(f"{name} {count}" for name, count in sorted(by_status.items())))
    by_capability = summary.get("by_capability") or {}
    if by_capability:
        print("按能力：" + "，".join(f"{name} {count}" for name, count in sorted(by_capability.items())))
    problems = payload.get("recent_problems") or []
    if problems:
        print("最近的回落与失败：")
        for row in problems:
            print(f"  · {row.get('at', '')} {row.get('capability', '')} [{row.get('status', '')}] "
                  f"{row.get('fallback', '') or row.get('detail', '')}")
    print(f"边界：{payload.get('boundary', '')}")
    return 0


def cmd_intake(args: argparse.Namespace) -> int:
    project = projects.load_project(args.project)
    cards = intake.next_questions(project)
    card = intake.build_task_card(project)
    if args.json:
        print(json.dumps({"questions": cards, "task_card": card}, ensure_ascii=False, indent=2))
    elif cards:
        _print_questions(cards)
    else:
        _print_task_card(card)
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    result = intake.record_answer(args.project, args.question_id, args.value, source="user")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result["next_questions"]:
        print("已记录。还有：\n")
        _print_questions(result["next_questions"])
    else:
        _print_task_card(result["task_card"])
    return 0


def _print_task_card(card: Dict[str, Any]) -> None:
    print("任务卡（确认后进入研究）：")
    print(f"  项目：{card.get('project_id')}")
    print(f"  种子：{card.get('seed_type')}｜{card.get('seed_summary')}")
    print(f"  平台：{card.get('platform')}｜读者：{card.get('audience')}")
    print(f"  长度：{card.get('length')} 字｜形态：{card.get('format')}")
    if card.get("angle_hint"):
        print(f"  角度：{card.get('angle_hint')}")
    if card.get("assumptions"):
        print("  假设：")
        for item in card["assumptions"]:
            print(f"    - {item}")
    if card.get("missing"):
        print(f"  还缺：{', '.join(card['missing'])}")
    print("\n确认：folovo confirm-task " + str(card.get("project_id")))


def cmd_task_card(args: argparse.Namespace) -> int:
    card = intake.task_card(args.project)
    if args.json:
        print(json.dumps(card, ensure_ascii=False, indent=2))
    else:
        _print_task_card(card)
    return 0


def cmd_confirm_task(args: argparse.Namespace) -> int:
    card = intake.confirm_task(args.project)
    if args.json:
        print(json.dumps(card, ensure_ascii=False, indent=2))
    else:
        print("任务卡已确认。下一步：folovo research " + args.project + " --preview")
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    result = research.run_research(
        args.project,
        preview=args.preview,
        sources=args.sources,
        days=args.days,
        max_items=args.max_items,
        add_urls=args.add_url,
    )
    if args.json:
        print(json.dumps({"coverage": result["coverage"], "queries": result["queries"], "items": result["items"][:10]}, ensure_ascii=False, indent=2))
        return 0
    cov = result["coverage"]
    print(f"研究完成：{cov.get('items', 0)} 条证据，{cov.get('facts', 0)} 条事实，{cov.get('independent_sources', 0)} 个独立来源")
    print(f"查询：{'；'.join(result['queries'])}")
    if cov.get("gaps"):
        print("缺口：")
        for gap in cov["gaps"]:
            print(f"  - {gap}")
    print("\nTop:")
    for item in result["items"][:8]:
        print(f"  [{item.get('evidence_id')}] {item.get('title')} — {(item.get('source') or {}).get('name')}")
    return 0


def cmd_search_plan(args: argparse.Namespace) -> int:
    plan = research.search_plan(args.project, limit=args.limit)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print("宿主 Agent 搜索计划（用你自己的 WebSearch/WebFetch，不需要搜索 API）：")
        for item in plan["queries"]:
            print(f"- [{item['source_hint']}] {item['query']}  ← {item['purpose']}")
        print("\n收集 3–8 个 URL 后：folovo add-sources " + args.project + " --url <URL>")
    return 0


def cmd_add_source(args: argparse.Namespace) -> int:
    result = research.add_source(args.project, args.url, kind=args.kind)
    print(json.dumps({"added": result.get("added"), "failed": result.get("failed"), "coverage": result.get("coverage")}, ensure_ascii=False, indent=2))
    return 0


def cmd_add_sources(args: argparse.Namespace) -> int:
    urls = list(args.url or [])
    if args.file:
        urls.extend([line.strip() for line in Path(args.file).expanduser().read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")])
    if not urls:
        print("错误：至少提供一个 --url 或 --file", file=sys.stderr)
        return 2
    result = research.add_sources(args.project, urls, kind=args.kind)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_coverage(args: argparse.Namespace) -> int:
    cov = research.coverage(args.project)
    print(json.dumps(cov, ensure_ascii=False, indent=2))
    return 0


def cmd_accept_gap(args: argparse.Namespace) -> int:
    result = research.accept_gap(args.project, note=args.note or "")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result.get("message", ""))
        for gap in result.get("gate", {}).get("accepted_gaps") or []:
            print(f"  - {gap}")
    return 0 if result.get("accepted") else 1


def cmd_topics(args: argparse.Namespace) -> int:
    topics = generate.generate_topics(args.project, count=args.count, use_model=not args.no_model)
    if args.json:
        print(json.dumps(topics, ensure_ascii=False, indent=2))
    else:
        _print_topics(topics)
        print("选择：folovo select-topic " + args.project + " <topic_id>")
    return 0


def cmd_select_topic(args: argparse.Namespace) -> int:
    topic = generate.select_topic(args.project, args.topic_id)
    print(f"已选择 {topic.get('id')}：{topic.get('title')}")
    print("下一步：folovo outline " + args.project)
    return 0


def cmd_outline(args: argparse.Namespace) -> int:
    outline = generate.generate_outline(args.project, topic_id=args.topic, sections=args.sections, use_model=not args.no_model)
    if args.json:
        print(json.dumps(outline, ensure_ascii=False, indent=2))
    else:
        _print_outline(outline)
        print("\n确认：folovo confirm-outline " + args.project + " " + outline.get("id", "O1"))
    return 0


def cmd_confirm_outline(args: argparse.Namespace) -> int:
    outline = generate.confirm_outline(args.project, args.outline_id)
    print(f"大纲 {outline.get('id')} 已确认。下一步：folovo draft {args.project}")
    return 0


def cmd_draft(args: argparse.Namespace) -> int:
    platform_list: List[str] = []
    for value in args.platform or []:
        platform_list.extend([part.strip() for part in value.split(",") if part.strip()])
    result = generate.generate_draft(args.project, outline_id=args.outline, platforms=platform_list or None, use_model=not args.no_model)
    draft = result["draft"]
    print(f"草稿：{draft.get('id')}｜{draft.get('word_count')} 字")
    for variant in result["variants"]:
        fit_info = variant.get("fit") or {}
        print(f"  {variant.get('platform')}: {variant.get('id')}｜fit={fit_info.get('verdict')}｜{variant.get('status')}")
    print("下一步：folovo review " + args.project + " " + draft.get("id", "D1"))
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    result = review_mod.review_draft(args.project, args.draft_id)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"质量门：{result.get('verdict')}")
        for issue in result.get("issues", []):
            print(f"  [{issue.get('level')}] {issue.get('message')}")
    return 0 if result.get("verdict") != "FAIL" else 1


def cmd_approve(args: argparse.Namespace) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("成稿批准必须在交互式终端中由本人完成；stdin/stdout 不是 TTY。", file=sys.stderr)
        return 2
    try:
        preview = review_mod.approval_preview(args.project, args.draft_id)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    fingerprint = preview["content_sha256"].split(":", 1)[-1][:12]
    print("即将批准成稿：")
    print(f"  项目：{preview['title']} ({preview['project']})")
    print(f"  草稿：{preview['draft_id']}｜平台：{preview['platform'] or '-'}")
    print(f"  审查：{preview['review_id']} / {preview['review_verdict']}")
    print(f"  内容指纹：{fingerprint}（完整 SHA-256：{preview['content_sha256']}）")
    if args.allow_unchecked:
        print(f"  例外：{args.exception_reason or '-'}")
    phrase = f"APPROVE {preview['draft_id']} {fingerprint}"
    try:
        answer = input(f"输入「{phrase}」确认批准，其他输入取消：").strip()
    except EOFError:
        print("未收到确认，已取消。", file=sys.stderr)
        return 2
    if answer != phrase:
        print("确认短语不匹配，已取消。", file=sys.stderr)
        return 2
    try:
        token = approval.issue_confirmation(
            args.project, args.draft_id, preview["review"], args.actor,
            allow_unchecked=bool(args.allow_unchecked),
            exception_reason=args.exception_reason or "", channel="cli")
        result = review_mod.approve_draft(
            args.project, args.draft_id, actor=args.actor, confirmation_token=token,
            note=args.note or "", allow_unchecked=bool(args.allow_unchecked),
            exception_reason=args.exception_reason or "")
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"已批准 {args.draft_id}；批准人：{result['draft']['approved_review']['actor']}。")
    print(f"下一步：folovo export-draft {args.project} {args.draft_id} --platform <platform>")
    print(f"可选：folovo deck {args.project} {args.draft_id}（生成静态演示稿）")
    return 0


def cmd_export_r2p(args: argparse.Namespace) -> int:
    result = exporting.export_r2p(
        args.project, args.draft_id, platform=args.platform or "",
        out=args.out or "", workspace=args.workspace or "", run=args.run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_export_draft(args: argparse.Namespace) -> int:
    results = {}
    if args.format == "editions":
        from .editions import export_editions
        results = export_editions(args.project, args.draft_id, args.platform or "",
                                  args.out or "", args.targets)
    if args.format == "artifact":
        results = exporting.export_artifact(args.project, args.draft_id,
                                            args.platform or "", args.out or "")
    if args.format in ("md", "both"):
        results["markdown"] = review_mod.export_draft(args.project, args.draft_id, platform=args.platform or "", out=args.out or "")
    if args.format in ("html", "both"):
        results["html"] = exporting.export_html(args.project, args.draft_id, platform=args.platform or "", out=args.html_out or "")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


def cmd_deck(args: argparse.Namespace) -> int:
    from . import deck_studio
    handled = deck_studio.handle_cli(args)
    if handled is not None:
        return handled
    result = deck.export_deck(
        args.project,
        args.draft_id,
        platform=args.platform or "",
        out=args.out or "",
        theme=args.theme or "",
        render=not args.no_render,
        tier=getattr(args, "tier", "") or "",
        creative=(json.loads(Path(args.creative_file).expanduser().read_text(encoding="utf-8"))
                  if getattr(args, "creative_file", "") else None),
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        tier_note = result.get("design_tier") or "draft"
        if result.get("tier_requested") and result["tier_requested"] != tier_note:
            tier_note += f"（请求 {result['tier_requested']}，已降级）"
        print(f"档位：{tier_note}")
        print(f"deck brief：{result['brief']}")
        print(f"讲者备注：{result['notes']}")
        if result.get("html"):
            print(f"演示稿：{result['html']}（{result['slides']} 页，theme={result['theme']}）")
        review = result.get("deck_review") or {}
        if review.get("verdict"):
            counts = review.get("counts") or {}
            print("版式审查：%s（%s error / %s warning）"
                  % (review["verdict"], counts.get("error", 0), counts.get("warning", 0)))
            if review.get("verdict") == "UNCHECKED":
                print("未检查：%s" % ", ".join(review.get("unchecked") or []))
            if result.get("audit_hint"):
                print(result["audit_hint"])
            if review.get("status") == "unavailable":
                print(review.get("reason", "共享层不可用，本次未做完整审查"))
        if result.get("renderer") == "missing":
            print(result.get("hint", "未找到 My Taste 渲染器。"))
        if result.get("error"):
            print(f"渲染失败：{result['error']}", file=sys.stderr)
    return 0 if result.get("ok") else 1


def cmd_delivery(args: argparse.Namespace) -> int:
    action = args.delivery_command
    if action == "coverage":
        result = delivery.build_coverage(args.project, profile=args.profile)
    elif action == "coverage-check":
        result = delivery.check_coverage(args.project, args.gold)
    elif action == "spine":
        result = delivery.build_spine(args.project)
    elif action == "path":
        result = delivery.select_path(args.project)
    elif action == "request":
        result = delivery.build_design_request(args.project, references_path=args.references or "")
    elif action == "check":
        result = delivery.check_design_result(args.project, args.result, measure=getattr(args, "measure", False))
    elif action == "measure":
        result = delivery.measure_html(args.html, chrome=args.chrome or "")
        if args.out:
            Path(args.out).expanduser().write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    elif action == "pdf-check":
        result = delivery.check_pdf(args.pdf, expect_pages=args.expect_pages)
        if args.out:
            Path(args.out).expanduser().write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    elif action == "audit":
        from . import deck_workbench
        result = deck_workbench.audit_deck_file(
            args.file, mode=args.mode, redline_path=args.redline or "",
            pdf_out=args.pdf_out or "", png_dir=args.png_dir or "",
            expect_pages=args.expect_pages, chrome=args.chrome or "", out=args.out or "")
    elif action == "diff":
        from . import deck_workbench
        result = deck_workbench.diff_deck_files(args.old, args.new, chrome=args.chrome or "")
    elif action == "status":
        result = delivery.delivery_state(args.project)
    elif action == "ready":
        result = delivery.mark_ready(args.project, design_check_path=args.design_check or "")
    elif action == "accept":
        result = delivery.record_acceptance(
            args.project, not args.reject, args.actor, reason=args.reason or "",
            artifact=args.artifact or "", modified=bool(getattr(args, "modified", False)),
            allow_exception=bool(getattr(args, "exception", False)))
    elif action == "false-ready":
        result = delivery.false_ready_summary()
    else:
        raise SystemExit("未知 delivery 子命令：%s" % action)
    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if action == "coverage":
            summary = result.get("summary") or {}
            print("覆盖：%s/%s covered，%s partial，%s missing（rate %.2f）" % (
                summary.get("covered", 0), summary.get("required", 0), summary.get("partial", 0),
                summary.get("missing", 0), summary.get("coverage_rate", 0)))
            for row in result.get("items") or []:
                print("  %s %-9s %s" % (row.get("id"), row.get("status"), row.get("question")))
        elif action == "coverage-check":
            summary = result.get("summary") or {}
            print("对 gold：%s（%s/%s covered，missing %s）" % (
                result.get("verdict"), summary.get("covered", 0), summary.get("required", 0),
                ", ".join(result.get("missing_ids") or []) or "无"))
        elif action == "spine":
            print("主线：%s" % result.get("thesis", ""))
            for row in result.get("sections") or []:
                print("  %s [%s] %s" % (row.get("id"), row.get("page_intent"), row.get("claim")))
        elif action == "path":
            print("路径：%s（%s）" % (result.get("path"), result.get("reason")))
        elif action == "request":
            plan = result.get("design_plan") or {}
            print("设计请求：%s；主题 %s；原语 %s 个；参考 %s 条；状态 %s" % (
                result.get("path"), result.get("theme") or plan.get("theme") or "未定",
                len(plan.get("primitives") or []), len(result.get("references") or []),
                result.get("status")))
        elif action == "measure":
            print("测量：%s 页 → %s" % (len(result.get("pages") or []), result.get("source", {}).get("html", "")))
        elif action == "pdf-check":
            print("PDF：%s（%s 页，%s 个中文字，%s 个替换字符）" % (
                result.get("verdict"), result.get("pages", 0), result.get("cjk_chars", 0),
                result.get("replacement_chars", 0)))
        elif action == "audit":
            rev = result.get("review") or {}
            cnt = rev.get("counts") or {}
            print("Deck 审计（%s）：%s · %d error / %d warning · %d 页 · 红线 %d 项" % (
                result.get("kind"), result.get("verdict"), cnt.get("error", 0),
                cnt.get("warning", 0), result.get("slide_count", 0), result.get("redline_checked", 0)))
            for finding in (rev.get("findings") or [])[:15]:
                p = "p%s " % finding["page"] if finding.get("page") else ""
                print("  [%s/%s] %s%s" % (finding.get("severity"), finding.get("code"), p, finding.get("detail")))
        elif action == "diff":
            pc = (result.get("pages") or {}).get("counts") or {}
            rc = (result.get("review") or {}).get("counts") or {}
            print("页序：%d → %d（+%d / -%d / 移动 %d / 改动 %d）｜审查：%s → %s（新 error %d）" % (
                pc.get("pages_before", 0), pc.get("pages_after", 0), pc.get("added", 0),
                pc.get("removed", 0), pc.get("moved", 0), pc.get("changed", 0),
                (result.get("review") or {}).get("verdict", {}).get("before"),
                (result.get("review") or {}).get("verdict", {}).get("after"), rc.get("new_errors", 0)))
        elif action == "check":
            print("设计检查：%s" % result.get("verdict"))
            for finding in result.get("findings") or []:
                print("  [%s] %s" % (finding.get("severity"), finding.get("detail")))
        elif action in ("ready", "accept"):
            print("交付状态：%s%s" % (
                result.get("state"), "（false ready）" if result.get("false_ready") else ""))
            for blocker in result.get("blockers") or []:
                print("  - %s" % blocker)
        elif action == "status":
            required = result.get("required") or {}
            print("交付状态：%s｜完整交付门：%s（%s）" % (
                result.get("state"), "需要" if required.get("required") else "不需要",
                required.get("reason", "")))
        elif action == "false-ready":
            print("Ready %s / false Ready %s（rate %.2f）" % (
                (result.get("summary") or {}).get("ready", 0),
                (result.get("summary") or {}).get("false_ready", 0),
                (result.get("summary") or {}).get("rate", 0)))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    if action == "check" and result.get("verdict") == "blocked":
        return 1
    if action == "audit" and not result.get("ok", True):
        return 1
    if action == "diff" and ((result.get("review") or {}).get("regressions") or []):
        return 1
    if action in ("ready", "accept") and not result.get("ok", True):
        return 1
    return 0


def cmd_platforms(_: argparse.Namespace) -> int:
    profiles = platforms.load_profiles()
    for key, profile in profiles.items():
        print(f"{key:<12} {profile.get('name'):<12} {profile.get('min')}-{profile.get('max')} 字｜{profile.get('tone')}")
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    step = agent.next_step(args.project, json.loads(args.planning) if args.planning is not None else None)
    if args.json or args.planning is not None:
        print(json.dumps(step, ensure_ascii=False, indent=2))
    else:
        print(step.get("message", ""))
        if step.get("next_command"):
            print("下一步：" + step["next_command"])
        if step.get("escape_command"):
            print("或（需用户明确同意）：" + step["escape_command"])
        if step.get("question_cards"):
            print("")
            _print_questions(step["question_cards"])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(agent.task_result(args.project), ensure_ascii=False, indent=2))
        return 0
    project = projects.load_project(args.project)
    context = generate.load_context(args.project)
    print(f"项目：{project.get('id')}｜{project.get('title')}")
    print(f"状态：{project.get('status')}｜种子：{project.get('seed_type')}｜平台：{project.get('primary_platform') or '未定'}")
    print(f"证据：{len(context['items'])} 条｜事实：{len(context['facts'])} 条｜选题：{len(context['topics'])} 个")
    if context["coverage"].get("gaps"):
        print("缺口：" + "；".join(context["coverage"]["gaps"]))
    if project.get("accepted_gaps"):
        print("已接受缺口：" + "；".join(project["accepted_gaps"].get("gaps") or []))
    cards = intake.next_questions(project)
    if cards:
        print("待回答：" + "；".join(card["id"] for card in cards))
    step = agent.next_step(args.project)
    if step.get("gaps"):
        print("阻塞：" + "；".join(step["gaps"]))
    if step.get("next_command"):
        print("下一步建议：" + step["next_command"])
    return 0


def cmd_projects(_: argparse.Namespace) -> int:
    for project in projects.list_projects():
        print(f"{project.get('id'):<48} {project.get('status'):<18} {project.get('title')}")
    return 0


def cmd_prompt(args: argparse.Namespace) -> int:
    pack = generate.prompt_pack(args.project, args.stage, platform=args.platform)
    text = json.dumps(pack, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).expanduser().write_text(text, encoding="utf-8")
        print(f"已写入 {args.out}")
    else:
        print(text)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    response = json.loads(Path(args.file).expanduser().read_text(encoding="utf-8"))
    result = generate.apply_response(
        args.project, args.stage, response,
        provenance={"host": args.host, "model": args.model, "session": args.session})
    print(json.dumps(result, ensure_ascii=False, indent=2)[:2000])
    return 0

def cmd_evaluation_deprecated(_: argparse.Namespace) -> int:
    print("folovo evaluation 已迁至 ovo-eval；请使用 `python3 -m ovo_eval ...`。"
          "此兼容提示保留一版。", file=sys.stderr)
    return 2


def cmd_media(args: argparse.Namespace) -> int:
    from .media import cli_media

    return cli_media(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folovo",
        description="Folovo：证据驱动的内容生产（写作主链）；可选 `signal` 子命令做多信源采集与时序。",
    )
    parser.add_argument("--version", action="version", version=f"folovo {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    signal = sub.add_parser(
        "signal",
        help="Signal 采集与本地时序（可选信源插件；写作主链不依赖）")
    signal_sub = signal.add_subparsers(dest="signal_command", required=True)

    sweep = signal_sub.add_parser("sweep", aliases=["search"], help="按关键词执行一次采集")
    sweep.add_argument("query", help="关键词；多个词用逗号、顿号或分号分隔")
    sweep.add_argument("--days", type=int, default=7, help="回溯天数（默认 7）")
    sweep.add_argument("--limit", type=int, default=60, help="返回条数上限（默认 60）")
    sweep.add_argument(
        "--sources",
        default="auto",
        help="auto/all/zh 或逗号分隔：aihot,reports,radar,rss,arxiv,hn",
    )
    sweep.add_argument("--en", default=None, help="arXiv / Hacker News 的英文别名")
    sweep.add_argument("--feed", action="append", default=[], help="追加自定义 RSS/Atom feed，可重复")
    sweep.add_argument("--half-life", type=float, default=7.0, help="新鲜度半衰期天数（默认 7）")
    sweep.add_argument("--per-source", type=int, default=None, help="单源原始条数上限")
    sweep.add_argument("--profile", action="append", default=[], help="feed profile：rsshub / wechat / local / all，可重复")
    sweep.add_argument("--db", default=None, help="SQLite 路径（默认 ~/.folovo/folovo.db）")
    sweep.add_argument("--no-db", action="store_true", help="不写入 SQLite")
    sweep.add_argument("--out", default="./runs", help="运行目录（默认 ./runs）")
    sweep.add_argument("--quiet", action="store_true", help="只打印路径和计数")
    sweep.set_defaults(func=cmd_sweep)

    doctor = signal_sub.add_parser("doctor", help="逐源体检，检查网络和解析")
    doctor.add_argument("--query", default="AI", help="体检用关键词")
    doctor.add_argument("--days", type=int, default=7)
    doctor.add_argument("--limit", type=int, default=3)
    doctor.add_argument("--sources", default="auto")
    doctor.add_argument("--en", default=None)
    doctor.add_argument("--profile", action="append", default=[], help="同时体检 feed profile")
    doctor.add_argument("--offline", action="store_true", help="离线自检：只校验信源适配器与本地配置，不发网络请求")
    doctor.set_defaults(func=cmd_doctor)

    sources = signal_sub.add_parser("sources", help="列出信源和默认 RSS")
    sources.set_defaults(func=cmd_sources)

    story = signal_sub.add_parser("story", help="读取 AIHOT 事件详情")
    story.add_argument("public_id", help="AIHOT storyPublicId")
    story.set_defaults(func=cmd_story)

    feeds = signal_sub.add_parser("feeds", help="查看 RSSHub / 公众号源清单")
    feeds.add_argument("--json", action="store_true")
    feeds.set_defaults(func=cmd_feeds)

    history = signal_sub.add_parser("history", help="查看 SQLite 中的历史运行")
    history.add_argument("--query", default=None)
    history.add_argument("--days", type=int, default=30)
    history.add_argument("--limit", type=int, default=50)
    history.add_argument("--db", default=None)
    history.add_argument("--json", action="store_true")
    history.set_defaults(func=cmd_history)

    trend = signal_sub.add_parser("trend", help="按天查看某个关键词的累积趋势")
    trend.add_argument("query")
    trend.add_argument("--days", type=int, default=30)
    trend.add_argument("--db", default=None)
    trend.add_argument("--json", action="store_true")
    trend.set_defaults(func=cmd_trend)

    export = signal_sub.add_parser("export", help="从 SQLite 导出累积条目")
    export.add_argument("--query", default=None)
    export.add_argument("--since", default=None, help="ISO 时间，例如 2026-11-01T00:00:00Z")
    export.add_argument("--out", default="./export.jsonl")
    export.add_argument("--db", default=None)
    export.set_defaults(func=cmd_export)

    start = sub.add_parser("start", help="创建内容项目，接受文章/产品/公司/事件/随机文本")
    start.add_argument("input", nargs="?", default="", help="输入文本、URL 或文件路径")
    start.add_argument("--type", default="auto", help="auto/article/product/company/event/text/person/technology/policy/mixed")
    start.add_argument("--project", default=None)
    start.add_argument("--file", default=None, help="md/txt/pdf 文件")
    start.add_argument("--url", default=None)
    start.add_argument("--platform", default=None)
    start.add_argument("--audience", default=None)
    start.add_argument("--length", type=int, default=None)
    start.add_argument("--defaults", action="store_true", help="用默认参数并直接生成任务卡")
    start.add_argument("--intent", default="", choices=["", "polish", "take", "news", "article",
                                                        "report", "deck"],
                       help="生产意图：polish/take/news/article/report/deck；不填按种子内容识别")
    start.add_argument("--json", action="store_true")
    start.set_defaults(func=cmd_start)

    route = sub.add_parser("route", help="按意图给任务分轻重：证据下限、必做阶段、默认演示稿档位")
    route.add_argument("text", nargs="?", default="", help="任务描述或种子文本")
    route.add_argument("--project", default="", help="按已有项目的意图和生产计划看")
    route.add_argument("--seed-type", default="", help="配合 text 使用的种子类型")
    route.add_argument("--json", action="store_true")
    route.set_defaults(func=cmd_route)

    cpack = sub.add_parser("compile-pack", help="单次调用意图路由与来源/正文 URL 白名单预检")
    cpack.add_argument("--prompt", required=True, help="用户任务描述")
    cpack.add_argument("--draft-file", default="", help="可选正文文件（检查其中 URL 白名单）")
    cpack.add_argument("--sources-file", default="", help="可选来源列表 JSON 文件")
    cpack.add_argument("--allow-domain", action="append", default=[], help="允许的域名（可重复）")
    cpack.add_argument("--json", action="store_true")
    cpack.set_defaults(func=cmd_compile_pack)

    watch_parser = sub.add_parser("watch", help="托管式内容监控：到期项目与下一步（不生成内容）")
    watch_sub = watch_parser.add_subparsers(dest="watch_action", required=True)
    w_create = watch_sub.add_parser("create")
    w_create.add_argument("project")
    w_create.add_argument("--interval-hours", type=float, default=24.0)
    w_create.add_argument("--by", required=True)
    w_create.add_argument("--json", action="store_true")
    w_status = watch_sub.add_parser("status")
    w_status.add_argument("--project", default="")
    w_status.add_argument("--now", default="")
    w_status.add_argument("--json", action="store_true")
    w_run = watch_sub.add_parser("run")
    w_run.add_argument("--project", default="")
    w_run.add_argument("--now", default="")
    w_run.add_argument("--json", action="store_true")
    for action in ("pause", "resume"):
        w = watch_sub.add_parser(action)
        w.add_argument("project")
    watch_parser.set_defaults(func=cmd_watch)

    mode_parser = sub.add_parser(
        "mode", help="协作模式：copilot / delegated / managed；只改谁确认，不改硬门")
    mode_parser.add_argument("project")
    mode_parser.add_argument("mode", nargs="?", choices=("copilot", "delegated", "managed"))
    mode_parser.add_argument("--json", action="store_true")
    mode_parser.set_defaults(func=cmd_mode)

    profile_parser = sub.add_parser(
        "profile", help="安装配置：core / professional / creative 各自缺什么")
    profile_parser.add_argument("--json", action="store_true")
    profile_parser.add_argument("--require", choices=("core", "professional", "creative"),
                                default="", help="未达到该配置时返回非零")
    profile_parser.set_defaults(func=cmd_profile)

    capabilities = sub.add_parser(
        "capabilities", help="共享能力接线记录：知识包/创意方向/渲染器哪些接上了、哪些回退了")
    capabilities.add_argument("--limit", type=int, default=5, help="最多列出几条最近的回落与失败")
    capabilities.add_argument("--json", action="store_true")
    capabilities.set_defaults(func=cmd_capabilities)

    intake_cmd = sub.add_parser("intake", help="返回下一组问题卡")
    intake_cmd.add_argument("project")
    intake_cmd.add_argument("--json", action="store_true")
    intake_cmd.set_defaults(func=cmd_intake)

    answer = sub.add_parser("answer", help="回答一个问题")
    answer.add_argument("project")
    answer.add_argument("question_id")
    answer.add_argument("--value", required=True)
    answer.add_argument("--json", action="store_true")
    answer.set_defaults(func=cmd_answer)

    task_card = sub.add_parser("task-card", help="展示任务卡")
    task_card.add_argument("project")
    task_card.add_argument("--json", action="store_true")
    task_card.set_defaults(func=cmd_task_card)

    confirm_task = sub.add_parser("confirm-task", help="确认任务卡")
    confirm_task.add_argument("project")
    confirm_task.add_argument("--json", action="store_true")
    confirm_task.set_defaults(func=cmd_confirm_task)

    research_cmd = sub.add_parser("research", help="扩展研究并建立证据账本")
    research_cmd.add_argument("project")
    research_cmd.add_argument("--preview", action="store_true")
    research_cmd.add_argument("--sources", default="auto")
    research_cmd.add_argument("--days", type=int, default=30)
    research_cmd.add_argument("--max-items", type=int, default=60)
    research_cmd.add_argument("--add-url", action="append", default=[])
    research_cmd.add_argument("--json", action="store_true")
    research_cmd.set_defaults(func=cmd_research)

    search_plan = sub.add_parser("search-plan", help="生成宿主 Agent 的搜索计划（不需要搜索 API）")
    search_plan.add_argument("project")
    search_plan.add_argument("--limit", type=int, default=8)
    search_plan.add_argument("--json", action="store_true")
    search_plan.set_defaults(func=cmd_search_plan)

    research.register_fact_pack_subcommand(sub)
    add_sources = sub.add_parser("add-sources", help="批量追加 URL 作为证据（host search 结果）")
    add_sources.add_argument("project")
    add_sources.add_argument("--url", action="append", default=[])
    add_sources.add_argument("--file", default=None, help="每行一个 URL 的文本文件")
    add_sources.add_argument("--kind", choices=["web_article", "official", "media", "community"], default="web_article",
                             help="来源类型；公司/产品/事件题材的官网、公告页用 official")
    add_sources.set_defaults(func=cmd_add_sources)

    add_source = sub.add_parser("add-source", help="追加一个 URL 作为证据")
    add_source.add_argument("project")
    add_source.add_argument("url")
    add_source.add_argument("--kind", choices=["web_article", "official", "media", "community"], default="web_article")
    add_source.set_defaults(func=cmd_add_source)

    coverage_cmd = sub.add_parser("coverage", help="查看证据覆盖与缺口")
    coverage_cmd.add_argument("project")
    coverage_cmd.set_defaults(func=cmd_coverage)

    accept_gap = sub.add_parser("accept-gap", help="明确接受证据缺口，记录原因后继续选题")
    accept_gap.add_argument("project")
    accept_gap.add_argument("--note", default="", help="为什么可以接受这些缺口")
    accept_gap.add_argument("--json", action="store_true")
    accept_gap.set_defaults(func=cmd_accept_gap)

    topics = sub.add_parser("topics", help="生成选题候选")
    topics.add_argument("project")
    topics.add_argument("--count", type=int, default=5)
    topics.add_argument("--no-model", action="store_true")
    topics.add_argument("--json", action="store_true")
    topics.set_defaults(func=cmd_topics)

    select_topic = sub.add_parser("select-topic", help="选择选题")
    select_topic.add_argument("project")
    select_topic.add_argument("topic_id")
    select_topic.set_defaults(func=cmd_select_topic)

    outline = sub.add_parser("outline", help="生成大纲")
    outline.add_argument("project")
    outline.add_argument("--topic", default=None)
    outline.add_argument("--sections", type=int, default=5)
    outline.add_argument("--no-model", action="store_true")
    outline.add_argument("--json", action="store_true")
    outline.set_defaults(func=cmd_outline)

    confirm_outline = sub.add_parser("confirm-outline", help="确认大纲")
    confirm_outline.add_argument("project")
    confirm_outline.add_argument("outline_id", nargs="?", default="O1")
    confirm_outline.set_defaults(func=cmd_confirm_outline)

    draft = sub.add_parser("draft", help="按平台生成草稿")
    draft.add_argument("project")
    draft.add_argument("--outline", default="O1")
    draft.add_argument("--platform", action="append", default=[])
    draft.add_argument("--no-model", action="store_true")
    draft.set_defaults(func=cmd_draft)

    review_cmd = sub.add_parser("review", help="质量门")
    review_cmd.add_argument("project")
    review_cmd.add_argument("draft_id", nargs="?", default="D1")
    review_cmd.add_argument("--json", action="store_true")
    review_cmd.set_defaults(func=cmd_review)

    approve = sub.add_parser("approve", help="由具名本人在终端批准草稿")
    approve.add_argument("project")
    approve.add_argument("draft_id", nargs="?", default="D1")
    approve.add_argument("--actor", required=True, help="具名批准人；MCP 不能代填")
    approve.add_argument("--note", default="", help="批准备注")
    approve.add_argument("--allow-unchecked", action="store_true",
                         help="审查结论不是 PASS/PASS_WITH_GAP 时启用显式例外")
    approve.add_argument("--exception-reason", default="", help="例外批准原因")
    approve.set_defaults(func=cmd_approve)

    export_draft = sub.add_parser("export-draft", help="导出草稿与证据附录")
    export_draft.add_argument("project")
    export_draft.add_argument("draft_id", nargs="?", default="D1")
    export_draft.add_argument("--platform", default=None)
    export_draft.add_argument("--format", choices=["md", "html", "both", "artifact", "editions"], default="md")
    export_draft.add_argument("--out", default=None, help="输出文件或 editions 的新目录")
    export_draft.add_argument("--targets", nargs="+", choices=["wechat", "blog", "deck", "pptx"],
                              help="editions 输出目标，默认全部")
    export_draft.add_argument("--html-out", default=None, help="HTML 输出路径")
    export_draft.set_defaults(func=cmd_export_draft)

    export_r2p = sub.add_parser("export-r2p", help="导出 research-to-publish 交付包；可选直接建 r2p source/topic/brief")
    export_r2p.add_argument("project")
    export_r2p.add_argument("draft_id", nargs="?", default="D1")
    export_r2p.add_argument("--platform", default=None)
    export_r2p.add_argument("--out", default=None, help="交付包目录")
    export_r2p.add_argument("--workspace", default=None, help="r2p workspace 目录")
    export_r2p.add_argument("--run", action="store_true", help="调用 r2p 建 source/topic/brief")
    export_r2p.set_defaults(func=cmd_export_r2p)

    deck_cmd = sub.add_parser("deck", help="把已批准稿导出为演示稿，或用 --studio 生成高审美多模态 Deck")
    deck_cmd.add_argument("project", nargs="?", default="")
    deck_cmd.add_argument("draft_id", nargs="?", default="D1")
    deck_cmd.add_argument("--platform", default=None)
    deck_cmd.add_argument("--out", default=None, help="输出目录（默认项目 exports/deck-<draft_id>）")
    deck_cmd.add_argument("--theme", default=None, help="cyber-mint / butter-cobalt / acid-noir / matcha-coral / ...")
    deck_cmd.add_argument("--tier", default="", choices=["", *deck.DECK_TIERS],
                          help="structural-draft / professional / creative")
    deck_cmd.add_argument("--no-render", action="store_true", help="只生成 deck brief 和讲者备注")
    deck_cmd.add_argument("--creative-file", default="", help="宿主创意方向与自由页面 JSON；生成实际 HTML")
    from . import deck_studio as _deck_studio_cli
    _deck_studio_cli.register_cli_args(deck_cmd)
    deck_cmd.add_argument("--json", action="store_true")
    deck_cmd.set_defaults(func=cmd_deck)

    delivery_cmd = sub.add_parser("delivery", help="专业交付闭环：覆盖、主线、路径、设计请求、Ready/Accepted")
    delivery_sub = delivery_cmd.add_subparsers(dest="delivery_command", required=True)
    d_coverage = delivery_sub.add_parser("coverage", help="从事实/大纲/页面生成内容覆盖清单")
    d_coverage.add_argument("project")
    d_coverage.add_argument("--profile", default="bp-investor")
    d_coverage.add_argument("--json", action="store_true")
    d_coverage.set_defaults(func=cmd_delivery)
    d_coverage_check = delivery_sub.add_parser("coverage-check", help="与独立的 coverage-gold 对账")
    d_coverage_check.add_argument("project")
    d_coverage_check.add_argument("--gold", required=True)
    d_coverage_check.add_argument("--json", action="store_true")
    d_coverage_check.set_defaults(func=cmd_delivery)
    d_spine = delivery_sub.add_parser("spine", help="生成叙事主线与 page-intent")
    d_spine.add_argument("project")
    d_spine.add_argument("--json", action="store_true")
    d_spine.set_defaults(func=cmd_delivery)
    d_path = delivery_sub.add_parser("path", help="选择 standard / freeform / hybrid 生产路径")
    d_path.add_argument("project")
    d_path.add_argument("--json", action="store_true")
    d_path.set_defaults(func=cmd_delivery)
    d_request = delivery_sub.add_parser("request", help="生成 design-request（覆盖、主线、参考、约束）")
    d_request.add_argument("project")
    d_request.add_argument("--references", default="", help="参考 JSON；只接受带 analysis/use 的条目")
    d_request.add_argument("--json", action="store_true")
    d_request.set_defaults(func=cmd_delivery)
    d_check = delivery_sub.add_parser("check", help="检查 design-result 是否满足合同与测量")
    d_check.add_argument("project")
    d_check.add_argument("--result", required=True)
    d_check.add_argument("--measure", action="store_true", help="产品自己用 headless Chrome 测量 HTML，不信任宿主自报")
    d_check.add_argument("--json", action="store_true")
    d_check.set_defaults(func=cmd_delivery)
    d_measure = delivery_sub.add_parser("measure", help="用 headless Chrome 测量带 data-deck-layout 的 HTML")
    d_measure.add_argument("--html", required=True)
    d_measure.add_argument("--out", default="")
    d_measure.add_argument("--chrome", default="")
    d_measure.add_argument("--json", action="store_true")
    d_measure.set_defaults(func=cmd_delivery)
    d_pdf = delivery_sub.add_parser("pdf-check", help="检查 PDF 页数、中文字符、替换字符与空页")
    d_pdf.add_argument("--pdf", required=True)
    d_pdf.add_argument("--expect-pages", type=int, default=0)
    d_pdf.add_argument("--out", default="")
    d_pdf.add_argument("--json", action="store_true")
    d_pdf.set_defaults(func=cmd_delivery)
    d_audit = delivery_sub.add_parser("audit", help="独立审计任意 .html / .pptx / .json deck（版式、红线、内部痕迹与可选 PDF/PNG 导出）")
    d_audit.add_argument("file", help=".html / .pptx / .json 文件")
    d_audit.add_argument("--mode", choices=["auto", "brief", "creative"], default="auto")
    d_audit.add_argument("--redline", default="", help="保密红线词表（JSON 或按行文本）")
    d_audit.add_argument("--pdf-out", default="", help="HTML 同步导出 16:9 矢量 PDF 并校验")
    d_audit.add_argument("--png-dir", default="", help="HTML 逐页渲染 PNG 供视觉复核")
    d_audit.add_argument("--expect-pages", type=int, default=0)
    d_audit.add_argument("--chrome", default="")
    d_audit.add_argument("--out", default="", help="写出完整审计报告 JSON")
    d_audit.add_argument("--json", action="store_true")
    d_audit.set_defaults(func=cmd_delivery)
    d_diff = delivery_sub.add_parser("diff", help="对比两版 .pptx / .html / .json deck 的页序改动与审查回归")
    d_diff.add_argument("old", help="旧版文件")
    d_diff.add_argument("new", help="新版文件")
    d_diff.add_argument("--chrome", default="")
    d_diff.add_argument("--json", action="store_true")
    d_diff.set_defaults(func=cmd_delivery)
    d_status = delivery_sub.add_parser("status", help="查看交付状态")
    d_status.add_argument("project")
    d_status.add_argument("--json", action="store_true")
    d_status.set_defaults(func=cmd_delivery)
    d_ready = delivery_sub.add_parser("ready", help="满足覆盖与设计检查后标记 Ready")
    d_ready.add_argument("project")
    d_ready.add_argument("--design-check", default="")
    d_ready.add_argument("--json", action="store_true")
    d_ready.set_defaults(func=cmd_delivery)
    d_accept = delivery_sub.add_parser("accept", help="记录用户接受/拒绝；Ready 后拒绝会记 false Ready")
    d_accept.add_argument("project")
    d_accept.add_argument("--actor", required=True)
    d_accept.add_argument("--reject", action="store_true")
    d_accept.add_argument("--reason", default="")
    d_accept.add_argument("--artifact", default="")
    d_accept.add_argument("--modified", action="store_true",
                          help="用户做了实质修改后采用；不计为直接采用")
    d_accept.add_argument("--exception", action="store_true",
                          help="人工例外接受（未 Ready 或哈希不符）；必须同时写 --reason")
    d_accept.add_argument("--json", action="store_true")
    d_accept.set_defaults(func=cmd_delivery)
    d_false = delivery_sub.add_parser("false-ready", help="统计 Ready 后被用户拒绝的比例")
    d_false.add_argument("--json", action="store_true")
    d_false.set_defaults(func=cmd_delivery)

    media_cmd = sub.add_parser("media", help="媒体兼容输出：公众号点击互动 GIF")
    media_sub = media_cmd.add_subparsers(dest="media_action", required=True)
    gif_cmd = media_sub.add_parser("gif", help="生成点击互动循环 GIF（微信阅读页不执行 SMIL 的可靠替代）")
    gif_cmd.add_argument("--title", default="点击卡片查看")
    gif_cmd.add_argument("--detail", default="这是点击后显示的内容")
    gif_cmd.add_argument("--out", required=True, help="输出 .gif 路径")
    gif_cmd.add_argument("--duration-ms", type=int, default=100)
    gif_cmd.add_argument("--font", default=None, help="中文字体 .ttf/.ttc 路径")
    gif_cmd.set_defaults(func=cmd_media)
    from .media import register_media_subcommands
    register_media_subcommands(media_sub, cmd_media)

    platforms_cmd = sub.add_parser("platforms", help="列出平台 profile")
    platforms_cmd.set_defaults(func=cmd_platforms)

    next_cmd = sub.add_parser("next", help="Agent-native：返回下一步唯一动作")
    next_cmd.add_argument("project")
    next_cmd.add_argument("--planning", help="strategy planning JSON; {} requests the current choices")
    next_cmd.add_argument("--json", action="store_true")
    next_cmd.set_defaults(func=cmd_next)

    status = sub.add_parser("status", help="查看内容项目状态")
    status.add_argument("project")
    status.add_argument("--json", action="store_true", help="输出统一任务状态")
    status.set_defaults(func=cmd_status)

    projects_cmd = sub.add_parser("projects", help="列出内容项目")
    projects_cmd.set_defaults(func=cmd_projects)

    prompt = sub.add_parser("prompt", help="输出某个阶段的 prompt pack（host 模式）")
    prompt.add_argument("project")
    prompt.add_argument("stage", choices=["seed_analyze", "topics", "outline", "draft", "platform_adapt"])
    prompt.add_argument("--platform", default=None)
    prompt.add_argument("--out", default=None)
    prompt.set_defaults(func=cmd_prompt)

    context_cmd = sub.add_parser("context", help="应用宿主已有业务上下文，避免重复询问")
    context_cmd.add_argument("project")
    context_cmd.add_argument("--file", required=True, help="宿主上下文 JSON")
    context_cmd.add_argument("--json", action="store_true")
    context_cmd.set_defaults(func=cmd_context)

    apply_cmd = sub.add_parser("apply", help="写入模型返回的 JSON（host 模式）")
    apply_cmd.add_argument("project")
    apply_cmd.add_argument("stage", choices=["seed_analyze", "topics", "outline", "draft", "platform_adapt"])
    apply_cmd.add_argument("--file", required=True)
    apply_cmd.add_argument("--host", default="", help="宿主名称，只记来源不做验收")
    apply_cmd.add_argument("--model", default="", help="宿主模型标识")
    apply_cmd.add_argument("--session", default="", help="宿主会话标识")
    apply_cmd.set_defaults(func=cmd_apply)

    evaluation_cmd = sub.add_parser(
        "evaluation", aliases=["evaluate"],
        help="已迁至 ovo-eval；此命令仅保留一版提示")
    evaluation_cmd.set_defaults(func=cmd_evaluation_deprecated)

    return parser


def cmd_context(args) -> int:
    from . import host_context
    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    project = host_context.apply_to_project(args.project, payload)
    if args.json:
        print(json.dumps(project, ensure_ascii=False, indent=2))
    else:
        print("已应用宿主上下文：%s（%s）" % (
            project.get("title") or project.get("id"),
            project.get("primary_platform") or "未定平台"))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    try:
        from . import telemetry as _telemetry
        _telemetry.set_entrypoint("cli")
        _telemetry.emit("product.invoked", status="pending",
                        product_event="cli.command.started",
                        details={"phase": "cli",
                                 "intent": (argv[0] if argv else "help")})
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
