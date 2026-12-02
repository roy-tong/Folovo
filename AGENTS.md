# AGENTS.md — Folovo

Instructions for coding agents working inside this repository. If you arrived as a research/content agent, the capability entry is [`skills/folovo/SKILL.md`](skills/folovo/SKILL.md) — read that instead of editing code first.

## What this repository is

Folovo is the fourth product in the OVO Lab product line, serving **content and document production**. It is **agent-native**: the user runs it inside their own agent. Skill/MCP are the primary surfaces; the CLI is for debugging and headless runs. Product name: **Folovo**. Internal engine: **Signal** (multi-source collection, normalization, deduplication, ranking, local time series).

It ships three surfaces over one behavior:

- CLI: `folovo` (`sweep`, `show`, `doctor`, `story`, `feeds`, `history`, `trend`, `export`, `sources`)
- MCP: `folovo-mcp` (stdio JSON-RPC, zero dependencies)
- Skill: `skills/folovo/SKILL.md`

Do not fork behavior between the three. `pipeline.run_sweep` is the single sweep entry; the CLI, MCP server and Skill call the same function. Do not add a scheduler, daemon or web UI.

## Layout

- `folovo/` — Python package. `sources.py` adapters, `feeds.py` feed profiles, `pipeline.py` sweep orchestration, `normalize.py` data contract, `dedup.py` clustering, `rank.py` ranking, `store.py` SQLite persistence, `render.py` Markdown brief, `cli.py`, `mcp.py`, `deck.py` (approved draft → My Voice deck brief + static HTML).
- Content workflow: `projects.py` workspace/state, `ingest.py` input/article extraction, `intake.py` question/task cards, `research.py` queries/evidence/facts/coverage, `generate.py` topics/outline/draft, `platforms.py` profiles/variants/fit, `review.py` quality gates, `models.py` host/API/none provider, `agent.py` next-step control.
- `skills/folovo/` — the shippable skill: `SKILL.md`, `references/schema.md`, `scripts/folovo`, `scripts/folovo-mcp`.
- `docs/` — product plan, architecture, data contracts and workflow design. Read `docs/00-产品方案-v1-20261130.md` before changing the content and document production workflow.
- `config/feeds.example.json` — copy to `~/.folovo/feeds.json` for account-level WeChat/wechat2rss feeds. Never commit account-level URLs.
- `.gitignore` — runtime runs, caches, local feeds, `__pycache__`.

## Command vocabulary (do not mix)

- `sweep` / `search` — one keyword-driven collection run. `--days`, `--limit`, `--sources`, `--profile`, `--feed`, `--en`, `--db`, `--no-db`, `--out`.
- `doctor` — per-source network/parse check. No DB write.
- `feeds` — show RSSHub routes and local feed config.
- `history` / `trend` / `export` — read the local SQLite time series.
- `story` — read one AIHOT event by `storyPublicId`.
- `show` — read the latest local run.

Content workflow commands: `next`, `start`, `intake`, `answer`, `task-card`, `confirm-task`, `research`, `search-plan`, `add-sources`, `add-source`, `coverage`, `accept-gap`, `topics`, `select-topic`, `outline`, `confirm-outline`, `draft`, `review`, `approve`, `export-draft`, `export-r2p`, `deck`, `platforms`, `status`, `projects`, `prompt`, `context`, `apply`. MCP exposes the same host delegation through `folovo_context` and `folovo_apply`. A polish project with sufficient source material accepts a host draft directly and skips research/topics/outline; `next` routes its existing valid draft straight to review. Host context accepts only manifest-like whitelisted fields and invalidates affected downstream artifacts when audience, platform or other inputs change.

Source ids: `aihot`, `reports`, `radar`, `rss`, `arxiv`, `hn`. Profiles: `rsshub`, `wechat`, `local`, `all`.
Evidence gate: `next` stops at `research` when external evidence (`items - seed_sources`) < 4, independent sources < 3, or a company/product/event seed lacks an official source. Independent sources are counted by original report: reprints and mirrors collapse into one group. `accept-gap --note` records an explicit user decision; gaps stay visible in `coverage` and `review`, and the acceptance expires when the gap list or the evidence snapshot changes (`accepted_stale`).

## Working rules

- **Python standard library only** for core code; keep Python 3.9 compatibility. No `match` statements; use `from __future__ import annotations`.
- **One behavior, three surfaces.** New capability goes into the package and is exposed by CLI, MCP and Skill together; do not duplicate logic in the Skill.
- **Task-driven only.** No cron, no launchd, no background watch. A sweep is one explicit task with a keyword.
- **Data contract is fixed.** All sources map to `folovo/1` fields in `normalize.py`; source-specific signals go into `native`. Update `skills/folovo/references/schema.md` when the contract changes.
- **Source adapters must fail soft.** One source error is recorded in `run.json` warnings; it must not kill the sweep.
- **Respect source terms.** AIHOT terms: personal research and internal use are free; external commercial products, client delivery, research reports, databases, plugins and RAG services require written authorization (`agent@virxact.com`). Do not remove attribution or canonical links. Do not fetch full text behind paywalls.
- **No secrets in the repo.** Account-level feed URLs, API keys and tokens stay in local config or environment variables.
- **No fabricated data.** An empty result is a valid result. Report source gaps rather than filling them from memory.
- **Agent-native control.** After every user action, call `next` (CLI) or `folovo_next` (MCP) and follow its `next_tool`/`next_command`; never hardcode the workflow. Skill/MCP are primary; CLI is debug/headless.
- **Discovery is host-first.** Use `search-plan` + the host agent's WebSearch/WebFetch + `add-sources`; mark official pages with `--kind official` for company/product/event seeds. A paid search API is only a headless fallback and is not required.
- **HTML export uses report-html.** `export-draft --format html|both` calls the local report-html generator; keep the Markdown source and evidence appendix.
- **Deck export is an optional adapter, not a new gate.** `deck` reads an approved draft and calls My Voice (`FOLOVO_MYVOICE_HOME` or a known local path). Structural/professional output writes `deck-brief.json`, `deck.md` and, when the renderer exists, `deck.html`. Creative output starts as `creative-plan.json` (schema `folovo.creative-plan/1`, built by `folovo/creative.py`): goal, audience, facts, gaps and the scene plan come from the ledger, while concept, motif, art direction and 3–5 visual references stay `pending_author`; visual QA items are read from My Voice's `qa-scorecard.md` and stay unchecked. It ships with a brief that has no fixed slides, and the host submits concept, visual references and free-form pages through `--creative-file` or MCP `creative`, producing actual HTML with `pending_visual_qa`. No PPTX yet; do not vendor My Voice assets into this repo. A missing renderer must return `renderer: missing`, never a fake deck. The evidence-boundary page is the last page, one page only, and compact (two facts plus the gap); body pages carry the argument, not repeated “未验证 / 不证明” notes. The export also returns `layout_audit` and `deck_review` (`ovo.deck-review/1`, rules in `ovo_content/deck.py`): claim counts vs rendered items, type-size floor, per-page text budget, light/dark flip rate, stage centering and safe area, measured page/column fill, card mid-gaps, footer overlap, narrative beats, chart coverage, source-anchor coverage, spine order, and boundary placement (`boundary_too_early`, `boundary_overuse`, `boundary_too_long`). A creative deck without `deck.measurements` (from the shell's `window.__deckLayout`) is `UNCHECKED`, never `PASS`; measured body font below 18px, page or column content under 50% of canvas height, a card with a >=55% mid gap, content overlapping the footer, broken media or overflow is an error. A submission with error-level findings is refused unless the host passes `audit_acknowledgement` to ship with a recorded reason. The creative shell owns a fixed canvas and a centered stage; do not go back to per-slide `min-height:100vh`. Use `python3 -m ovo_content deck diff old.json new.json` before shipping a revision; it lists removed, added and changed pages so a rewrite cannot silently drop the previous argument.
- **Blind evaluation is evidence, not self-certification.** `evaluation.py` owns `prepare` / `submit` / `reveal` / `adopt` / `report` for CLI and MCP. Use only authorized outputs; keep packet identities randomized and original-source mapping under `private/`. Require an actual independent human reviewer, complete hash-locked pre-reveal reviews, and hashed full-size plus contact-sheet images for visual acceptance. Hard failures block adoption. Missing reviews stay `not_run` / `pending_human_review` with null values; `direct` adoption requires an actual used artifact whose SHA-256 equals the selected candidate. Never invent a reviewer, score or adoption.
- **Business language is part of the gate.** Drafts and decks follow My Voice: name who does what and the business result; titles state a judgment. Remove empty claims (赋能 / 助力 / 打造 / 闭环 / 抓手 / 全链路 / 端到端 / 生态 / 护城河 / 无缝 / 一站式 / 强大 / 领先) and translationese (「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」). `review` attaches `language` findings from the shared layer; engine terms in an article are a fail, style warnings make the verdict `PASS_WITH_GAP`. The prompt pack appends the same rule to topics, outline, draft and platform adaptation.
- **Human gates are mandatory for the applicable path.** Task card and draft approval remain explicit; the full article workflow also confirms topic and outline. Direct polish must not invent those candidates merely to satisfy a state machine. Its review does not require external research or an article minimum length, but numbers are checked against the original and any added/deleted/changed count fails; maximum platform length and approval remain. Platform variants may change structure, length, tone and CTA, but never facts, numbers, quotes or key counterevidence. Approval requires a review record for that exact draft whose content hash still matches; every platform variant is fact-checked and approved independently before export.
- **Intake is guided, not a form.** At most 3 questions per turn; every question explains why, offers a default/example, and can be skipped. Record assumptions; never re-ask answered questions.
- **Keep the OVO Lab boundary.** Folovo is in local incubation; do not claim it is a delegated service or add it to family BP/GTM without a real task and L2/L3 acceptance.

## Verification

Run before claiming a change is done:

```bash
python3 -m py_compile folovo/*.py
python3 -m folovo.cli --version
python3 -m folovo.cli feeds
python3 -m folovo.cli sweep "机器人" --limit 3 --sources radar --db /tmp/folovo-check.db --out /tmp/folovo-check
python3 -m folovo.cli history --query "机器人" --db /tmp/folovo-check.db --days 7
python3 -m folovo.cli trend "机器人" --db /tmp/folovo-check.db --days 7
python3 -m folovo.cli next <project> --json
python3 -m folovo.cli deck --help
python3 -m unittest discover -s tests -v
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -m folovo.mcp
```

Do not commit generated runs, local feeds, caches or `__pycache__`.
