# Feature status

Last updated: 2026-12-12 · Version: 0.23.0

States: **Available** means exercised end to end and covered by tests. **Preview** means it works but has less mileage or a known gap. **Not yet** means it is designed but not shipped.

Folovo remains in **early preview**. L2/L3 acceptance has not passed and it is not a delegated service. The scenario declarations below are discovery and verification references, not adoption claims.

## WeChat compatibility layer and GIF fallback (0.23.0, 2026-12-12)

- `folovo/wechat_compat.py` is the single home for the editor transforms (list markers, quote→section, table/pre width exemptions, code resets, local image decoding, SVG wrapper, multi-image grid) and exposes `WECHAT_COMPAT_PROFILE`; `renderers/wechat.py` is a thin theme-aware projection.
- Shared `ovo_content.frontend_compat.audit_wechat_html` now reports `wechat_list_marker_missing`, `wechat_table_ignore_width_missing`, `wechat_code_ignore_width_missing`, `wechat_blockquote_double_bar` and `wechat_smil_paused`, so the same constraints the renderer fixes are auditable.
- `folovo media gif` builds the looping click→reveal GIF fallback (`folovo/media.py`, optional `folovo[gif]` with Pillow) for clients that do not execute SMIL.
- **Verification:** `tests/test_wechat_svg_mermaid_grid.py` (8), `tests/test_media_gif.py` (2, skipped without Pillow) and shared `tests/test_visual_and_compat.py` (6) pass; full offline and ovo-lab suites pass. Real-editor paste/QR checks remain manual.

## SVG interaction, Mermaid and multi-image grid (0.22.0, 2026-12-11)

- ` ```svg ` fenced blocks keep inline SVG and SMIL motion (`animate`, `animateTransform`), strip scripts / event handlers / `javascript:` URLs, and are wrapped in a `data-ignore-width` scroll section with `max-width:100%`.
- ` ```mermaid ` fenced blocks render through `FOLOVO_MERMAID_RENDERER` (stdin source → stdout SVG). A missing or failing renderer is an explicit error; the product never invents a diagram.
- Consecutive standalone images render as a 2–3 column WeChat grid with `data-ignore-width`; a single image stays a `<figure>`.
- **Verification:** `tests/test_wechat_svg_mermaid_grid.py` covers SVG sanitization/motion, Mermaid success/missing/failure, 2 / 4 image grids and `begin="click"` preservation under both the core fallback parser and the `.venv` editions install. Local simulation `svg-grid-test.md` reaches 0 error / 0 warning. Pasted into the real mp.weixin.qq.com editor on 2026-12-11 (draft `SVG 互动与多图网格实机验收`): SVG motion, Mermaid SVG and the 2-image grid render; the table-level `data-ignore-width` fixed the structure-check overflow warning.
- **Reader limitation (2026-12-12):** the tested WeChat reader does not execute SMIL click/autoplay, so a tap-to-reveal inline SVG stays static. Keep `svg` blocks for static diagrams; use GIF/WebP for motion, or link to an H5/mini-program for true interaction. The lab includes a GIF fallback (`click-interaction.gif`, draft `点击互动动图验收`).

## WeChat frontend compatibility (0.21.1, 2026-12-11)

- The WeChat renderer now keeps native list markers (`list-style-type: disc/decimal` + `padding-left`), converts `<blockquote>` to `<section>` to avoid WeChat's own grey quote bar, and exempts tables/pre from the editor width checker with `data-ignore-width`.
- Table cells use `word-break: keep-all`, so long four-column tables scroll horizontally on a 375px screen instead of wrapping character by character.
- Code blocks reset `text-align` / `letter-spacing` / `word-spacing` and remove the inline-code background inside `<pre>`, so WeChat's justify typography cannot break code.
- Local image paths are URL-decoded before inline embedding; Chinese filenames now become data URIs in WeChat, blog, slides and editable PPTX (previously the percent-encoded path was treated as missing).
- **Verification:** `tests/test_multiformat_visuals.py` covers Chinese image paths, list markers, width exemptions and code styles; the full offline suite passes (280 tests; core install 12 skipped, `.venv` 6 skipped). A local editor simulation over a 48.7K-character research report (9 tables, 1 image) and a mixed fixture (quote / lists / code / table / image) reaches 0 error / 0 warning. Pasted into the real mp.weixin.qq.com editor on 2026-12-11 (article draft `公众号前端验收测试`): title, lists, quote, table, code, image upload (the data URI was auto-uploaded to WeChat), footnotes and the source box all render correctly; reader preview via QR scan was not completed.

## Named approval and editorial handoff (0.18.0, 2026-12-09)

- Final approval requires a named human actor, an interactive TTY and the displayed confirmation phrase (`APPROVE <draft> <content-fingerprint>`). The CLI issues a signed, short-lived confirmation bound to the project, draft, review and content hash; the Python API refuses a bare actor string. MCP `folovo_approve` never records approval; it returns the command for the user to run.
- The approval record binds the review ID, review verdict, content hash, host-context revision and timestamp. Review verdicts outside `PASS` / `PASS_WITH_GAP` require `--allow-unchecked` plus a recorded `--exception-reason`; `FAIL` is always refused.
- Exported content artifacts carry the same `approval` object. Growovo checks the named actor, channel, review verdict, exception reason, content hash and cited review before accepting the handoff; it still grants no send authorization.
- **Verification:** `tests/test_review_gates.py` covers the named actor, non-passing exception and MCP refusal; the full offline suite passes. No real named approval or customer adoption has been recorded.

## Host planning and delegated modes (0.16.0, 2026-12-07)

- `folovo next --planning` / MCP `folovo_next(planning=...)` expose current facts, open actions and a saved decision. The host returns `plan / wait / stop`; stale basis, unavailable choices, same-phase conflicts and unknown observations are rejected. A changed source, draft or review returns the project to `awaiting_host`.
- `folovo mode` adds `copilot` / `delegated` / `managed`. The mode changes who confirms the topic and outline only; the task card, final approval, evidence, platform and number gates stay unchanged.
- `folovo watch create|status|run|pause|resume` is an explicit due-project check. It never generates content, installs a daemon or runs in the background.
- MCP exposes `folovo_project`, `folovo_status`, and `folovo_editorial_memory`. Install profiles are `core` / `professional` / `creative`, with `folovo profile --require`.
- **Verification:** the full offline suite passes. No external publication, customer acceptance or delegated-service claim is made by this release.

## Scenario declarations

| Scenario ID | State | Entrypoints and expected output | Test / evidence / status references | Missing acceptance |
| --- | --- | --- | --- | --- |
| `direct-polish` | Preview | CLI `start --intent polish` → `confirm-task` → `prompt` / `apply` → `next`; MCP `folovo_start` / `folovo_draft` / `folovo_apply` / `folovo_next`. Reviewed polished draft with original-number checks, without research/topics/outline. | `test_host_open_workflow.py`, `test_review_gates.py`; status: 0.11.1 rerun in Known gaps | Named human final approval, independent blind review, direct-use adoption, L2/L3 |
| `open-host-collaboration` | Preview | CLI `context` / `prompt` / `apply` / `next`; MCP `folovo_context` / `folovo_apply` / `folovo_next` (there is no MCP prompt tool). Revision-bound artifacts, provenance, selective invalidation and next action. | `test_host_open_workflow.py`, `test_knowledge_bridge.py`; evidence: `docs/02-真实任务验收-20261130.md` | Independent cross-host real-task acceptance, named outcome acceptance, L2/L3 |
| `creative-deck-delivery` | Preview | CLI `deck --tier creative` / `--creative-file`; MCP `folovo_export` (`format=deck`). Outputs `creative-plan.json`, a brief and host-authored static `deck.html` with `pending_visual_qa`; no PPTX. | `test_deck_tiers.py`, `test_deck_creative_plan.py`, `ovo-lab/tests/test_blind_review_surfaces.py`; synthetic fixture only | Independent human visual QA, real blind review, direct/edited adoption, L2/L3 |

The actual evaluation entry is `python3 -m ovo_eval` (CLI only; Folovo keeps one deprecation hint), with submit/reveal/report/adopt documented in `docs/evaluation.md`. It starts at `not_run` / `pending_human_review`; no real blind review or adoption has been supplied.

## Content workflow

| Capability | State | Evidence / notes |
| --- | --- | --- |
| Open input (article, product, company, event, person, technology, policy, free text) | Available | `ingest.detect_seed_type`; unit tests and three real runs |
| Guided intake, at most 3 questions per turn | Available | Question cards carry `why`, options, default, skip and examples |
| Task card with human confirmation | Available | `agent.next_step` sets `requires_user_confirmation`; research is rejected before confirmation |
| Evidence ledger with IDs, facts, entities and coverage | Available | `items.jsonl`, `facts.jsonl`, `entities.json`, `coverage.json` |
| Evidence gate before topics | Available | External evidence ≥ 4, independent sources ≥ 3 (reprints merge into one), official source for company/product/event |
| Explicit gap acceptance | Available | `accept-gap --note`; gaps remain visible and the acceptance expires when the gap list or evidence snapshot changes |
| Host-first search plan | Available | Short entity + intent queries; the agent uses its own WebSearch/WebFetch |
| Official source tagging | Available | `add-sources --kind official`; existing URLs can be reclassified |
| Topic candidates with mode-dependent confirmation | Available | 3–5 evidence-grounded topics; `copilot` sets `requires_user_confirmation=true`, `delegated` / `managed` let the host confirm from the stated goal |
| Outline with mode-dependent confirmation | Available | Sections carry key points, evidence IDs and word targets; same mode policy as topics |
| Collaboration modes (`copilot` / `delegated` / `managed`) | Preview | `folovo mode <project> <mode>`; changes who confirms topic and outline only; evidence, platform, number and final-approval gates unchanged; `tests/test_modes.py` |
| Due-project watch (`watch create/status/run/pause/resume`) | Preview | Explicit host step; reports due projects and next action, never generates content, installs a daemon or runs in the background; `tests/test_watch.py` |
| Canonical draft plus platform variants | Preview | WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn, video |
| Platform hard limits | Available | Length and paragraph limits fail review; Xiaohongshu variants are capped |
| Quality gate (citations, unsupported claims, numbers, diversity, platform) | Preview | Approval binds to the reviewed content hash; every platform variant gets its own fact check; numbers compare value and unit; business-language audit blocks internal artefact names and warns on AI filler, translationese and slogans; 21 unit tests; organisation tables use the shared `ovo.table-review/1` role and source columns |
| Deck narrative and revision audit | Preview | `ovo.deck-review/1` accepts a narrative contract (investor ten beats / product seven-node chain) and flags missing beats, dangling pages and long decks without charts or images; `ovo_content deck diff` lists removed, added and changed pages between two revisions; measured page labels, text-block collisions, metric scope and per-finding `audit_waivers` survive into review |
| Professional delivery loop (`delivery`) | Preview | `content_coverage` (page + evidence, not outline only), `coverage-gold` comparison, `narrative_spine` with page intents, `standard/freeform/hybrid` path selection, `design_request` / `design_check` (including `theme` and a 4–8 primitive `design_plan`), Ready/Accepted and false-Ready. `design_check` refuses missing references, coverage mapping or measurements; body font below 18px, page fill below 50%, overflow and footer overlap block Ready. V4 measured 34 pages and was blocked on coverage and design, not silently passed. `pdf-check` covers page count, extractable Chinese, replacement characters and empty pages; `visual` requires subject/carries/source on image and chart pages; `delivery_required` bypasses the full loop for ordinary articles. No real Accepted run yet. |
| Multi-format editions | Preview | `export-draft --format editions` shares approved blocks, citations and page layout across WeChat, blog, HTML slides and editable PPTX text. |
| Markdown and HTML export | Preview | HTML uses the local report-html generator when installed |
| research-to-publish handoff | Preview | Evidence bundle, claims, topic and brief; multi-source case passed |
| Static HTML deck from an approved draft | Preview | `deck.py` builds a five-page brief from the evidence ledger; the executable declared by My Taste `manifest.json` renders it. Success requires fresh non-empty HTML and a matching `render-manifest.json`; pure creative briefs use `render_creative.py`, mixed decks use `render_deck.py`, and the selected executable identity is recorded. The result includes `layout_audit` and `deck_review` (`ovo.deck-review/1`) for claim reconciliation, type floor, text budget, theme flips, stage/safe area, measured page/column fill, card gaps, footer overlap, broken media, narrative beats, anchor coverage, spine order and one compact boundary page. A creative deck without measurements is `UNCHECKED`; error findings require acknowledgement. Keeps evidence IDs and gaps; labels the result a structural draft; designed decks need My Taste Creative Direction; requires My Taste; no PPTX. |
| Creative deck tier with real creative planning | Preview | `creative.py` turns the deck brief into `folovo.creative-plan/1`: business goal, audience, fact pack, gaps and the scene plan are filled from the ledger, while concept, motif, art direction and visual references stay `pending_author` — the machine does not write them. Visual QA items are read from My Taste's `qa-scorecard.md` and stay `unchecked`. Host submissions are checked against the same plan (3–5 references per the module contract); the plan now carries a page contract (label, metrics, blocks), a named My Taste theme and a 4–8 primitive design plan; its digest and open fields are stored with the export. Falls back to the professional tier with the reason recorded when the module is unavailable; a synthetic free-form HTML deck has been generated and browser-checked; no real customer creative deck or human signoff has been accepted. |
| Blind content/visual evaluation | Preview | `ovo_eval.blind_review` requires separate original/blinded files; `Folovo/folovo/evaluation.py` is a compatibility facade, prepares relative-name opaque packets, anchors independent human reviews in a coordinator hash chain, derives reveal/report/adoption from verified records, requires per-image/page attestations, and cross-checks canonical-hashed adoption against original hashes. Fixture tests pass; no real blind review or adoption run has been supplied. |
| Host-mode generation (`prompt` / `apply`) | Available | No API key required; used in three real runs |
| OpenAI-compatible API mode | Preview | Optional; not required for the product |

## Surfaces

| Surface | State | Notes |
| --- | --- | --- |
| CLI | Available | Most mileage; `next` is the control surface |
| MCP (stdio, zero dependencies) | Preview | 39 tools with schema and gate parity checks |
| Skill | Preview | `skills/folovo/SKILL.md`; same package behavior |

## Sources

| Source | State | Notes |
| --- | --- | --- |
| AIHOT | Available | Personal research use free; external commercial use needs written authorization |
| AI News Radar | Available | Archive JSON adapter |
| Chinese / English RSS | Available | Feed profiles for RSSHub and account-level feeds |
| WeChat | Preview | No direct API; account-level feeds via wechat2rss or RSSHub |
| arXiv / Hacker News | Available | English sources |
| Host-agent WebSearch/WebFetch | Available | Preferred discovery path; no paid search API required |
| Paid search API | Not yet | Deliberately out of core; headless fallback only |

## Known gaps

- Four released-product sessions reached their L2 review points but did not pass L2 acceptance; the direct-polish rerun on 0.11.1 reaches `review_passed` and stops at `approve`. The named-approval mechanism now exists, but no real named-human approval run, direct-use adoption, passed L2/L3 acceptance or L4 evidence exists yet.
- The three real end-to-end topics were produced on v0.6.0. v0.7.0 and v0.7.1 verified the gate and quality fixes separately, not a new full content chain.
- Evidence items created before v0.7.0 have no `content_excerpt`; number checks fall back to the 300-character summary until the project is researched again.
- Direct polish no longer requires external independent sources or an outline. Full articles keep the evidence and outline gates; newsletter fallback preserves the full draft and platform length limits still apply.
- Deck output is a static HTML adapter that requires My Taste; the separate editions export supports editable PPTX text. v0.8.0 is a rename release and does not add formats; v0.9.0 adds the optional deck adapter.
- MCP and Skill surfaces have less mileage than the CLI.
- AIHOT and other sources keep their own terms; Folovo does not grant rights to third-party content.
