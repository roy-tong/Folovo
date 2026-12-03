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

Content workflow commands: `next`, `start`, `intake`, `answer`, `task-card`, `confirm-task`, `research`, `search-plan`, `add-sources`, `add-source`, `coverage`, `accept-gap`, `topics`, `select-topic`, `outline`, `confirm-outline`, `draft`, `review`, `approve`, `export-draft`, `export-r2p`, `deck`, `delivery`, `platforms`, `status`, `projects`, `prompt`, `context`, `apply`. `delivery` owns the post-deck loop: `coverage`, `coverage-check`, `spine`, `path`, `request`, `measure`, `check`, `status`, `ready`, `accept`, `false-ready`. MCP exposes the same host delegation through `folovo_context` and `folovo_apply`. A polish project with sufficient source material accepts a host draft directly and skips research/topics/outline; `next` routes its existing valid draft straight to review. Host context accepts only manifest-like whitelisted fields. `folovo.host-context/2` applies sequential `patch` / `replace` / `remove` operations at whitelisted JSON-pointer-like paths on a deep copy; `/1` remains compatible. Effective context (including `product`) persists and enters prompt packs. Only effective business changes increment `host_context_revision`; generated/reviewed/approved artifacts are stamped. Host responses omitting revision mean revision 0 and are rejected when current revision is newer. Draft/platform prompt packs issue `prompt_sha256` plus `writing_engine`; host responses must echo both, and apply validates the persisted issuance stage/platform/revision without reloading the module. Direct submissions without that verified binding stay unattributed. Select/confirm/apply/review/approve/export/deck reject invalidated or old-revision dependencies. Export/deck require approval bound to the current review ID, artifact/review content hash and context revision, including independently approved variants; missing approval hashes require reapproval. Length changes preserve topics but invalidate outlines/downstream; format/angle changes invalidate topics/downstream. Unaffected topics/outlines retain validity and are re-stamped. `next` routes to the earliest regeneration stage.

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
- **Deck export is an optional adapter, not a new gate.** `deck` reads an approved draft and loads My Voice Creative Direction / Document Renderer through `manifest.json` (`FOLOVO_MYVOICE_HOME` or a known local path), never by guessing `registry/render_deck.py`. Writing Engine is loaded through the same shared record API for model/host writing prompts and its identity is persisted with resulting drafts. Renderer success requires newly created non-empty HTML and a matching valid `render-manifest.json` in previously absent per-invocation staging paths; inode/size/mtime are not freshness evidence. The executable is re-resolved/re-hashed after execution, any change rejects output, and the validated pair is published under an exclusive lock with rollback. Full manifest/module/entry/executable hashes are recorded. Structural/professional output writes `deck-brief.json`, `deck.md` and, when the renderer exists, `deck.html`. Creative output starts as `creative-plan.json` (schema `folovo.creative-plan/1`, built by `folovo/creative.py`): goal, audience, facts, gaps and the scene plan come from the ledger, while concept, motif, art direction and 3–5 visual references stay `pending_author`; visual QA items are read from My Voice's `qa-scorecard.md` and stay unchecked. It ships with a brief that has no fixed slides, and the host submits concept, visual references and free-form pages through `--creative-file` or MCP `creative`, producing actual HTML with `pending_visual_qa`. No PPTX yet; do not vendor My Voice assets into this repo. A missing renderer must return `renderer: missing`, never a fake deck. The export also returns `layout_audit` and `deck_review` (`ovo.deck-review/1`): claim counts vs rendered items, type-size floor, per-page text budget, light/dark flips, stage centering/safe area, measured page/column fill, card mid-gaps, footer overlap, broken media, narrative beats, chart and source-anchor coverage, spine order and one compact boundary page at the end. A creative deck without browser measurements is `UNCHECKED`, never `PASS`; The shell also reports each page's rendered theme and item count: mark repeated content units with `data-deck-item` (or wrap them in `data-deck-items`) so a title that promises seven assets and renders three is caught; a count promise without measured items is `UNCHECKED`. error-level findings require a recorded `audit_acknowledgement`. Use `python3 -m ovo_content deck diff old.json new.json` before shipping a revision.
- **Blind evaluation is evidence, not self-certification.** `evaluation.py` owns `prepare` / `submit` / `reveal` / `adopt` / `report` for CLI and MCP. Every candidate requires separate authorized original and blinded `review_path` files; original bytes, both hashes, and identity mapping stay private, while public packets contain only blinded bytes and neutral relative filenames. Require an actual independent human reviewer, coordinator-anchored pre-reveal reviews, and hashed full-size/contact-sheet images with per-image and reviewed-page attestations. Submit copies visual evidence into private per-review storage before locking its hash; reveal/report/adopt revalidate the preserved bytes, dimensions, kind and page attestations rather than depending on mutable external image paths. Reveal/report/adopt derive again from verified records rather than trusting `revealed.json`; adoption records are canonical-hashed and cross-checked. Hard failures block adoption. Missing reviews stay `not_run` / `pending_human_review` with null values; `direct` compares the actual used artifact with the verified original hash. Never invent a reviewer, score or adoption.
- **Platform knowledge is applied, not just loaded.** `knowledge.overlay()` records `applied_rules` (the rule IDs that actually changed a profile) alongside the pack digest; only rules whose prefix belongs to Folovo are applied, so a shared pack cannot silently override a product's editorial defaults. Keep this trace when changing the knowledge bridge.
- **Measurement is product-side when possible.** `delivery measure` runs headless Chrome against a self-contained HTML that carries `data-deck-layout`, records `measurement_source` (browser + HTML SHA-256), and `delivery check --measure` overrides host-reported measurements. `design-check` loads the deck document and reruns the shared `deck-review` instead of trusting a submitted verdict; a result without a deck document is blocked. The host may still fabricate a consistent HTML+measurements pair; the sanctioned path is the product-side measurement, not self-reported numbers. PDFs get a separate `pdf-check` for page count, extractable Chinese, replacement characters and empty pages; HTML passing is not PDF delivery. Pages with images or charts must declare `visual.subject / carries / source`; missing fields are errors. `delivery_required` keeps the full loop for BP/deck/pitch, creative/professional tiers and deck/design/report formats, and leaves ordinary articles and one-off drafts out.
- **Delivery is a state machine, not an export label.** `delivery` turns a deck into a professional delivery: content coverage against an independent `coverage-gold`, a narrative spine with page intents, a production path, a design request, and a design check that refuses missing references, missing coverage mapping or missing measurements. `Ready` requires a PASS coverage-check and a ready design-check; `Accepted` requires a real person or use record; a rejected Ready is recorded as `false_ready`. Every Ready binds an immutable snapshot: project/content revision, HTML/PDF SHA-256, coverage-check and design-check hashes, and required formats. Any later content or file change makes the state `ready_stale`; `accept` then refuses unless the caller records an explicit `allow_exception` with a reason. A missing required PDF blocks Ready. Ready, blocked, accepted and rejected all append to one `delivery_events.jsonl` ledger, and false-Ready, pending rate, reviewed error rate and direct adoption rate are computed from that ledger only. Do not treat `renderer` identity, file export, or a `PASS` deck-review as delivery quality; a mechanical PASS is not a design review.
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
