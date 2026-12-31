# Changelog

## 1.6.8 — 2026-12-31

### Fixed

- Make RSS knowledge-bridge test fixture `pubDate` relative to current time so the `days=30` window never expires on calendar dates (fixes `test_rss_runtime_executes_shared_acquisition` failure from 2026-12-31 onwards).

## 1.6.7 — 2026-12-28

### Fixed / Changed

- **Python 3.9 Compatibility & CLI Size Guard**: Restores Python 3.9 test compatibility and keeps `folovo/cli.py` within the module line-count guard (merged PR #25).
- **3+1 Consolidation Alignment**: Documents consolidation of Folovo research/deck workflows into `Resovo` and marketing copy/lander checks into `Adovo`, while keeping `folovo` CLI and MCP contracts backward compatible.

### Verification

- Offline unit tests, out-of-box default tests, and wheel packaging checks pass.

## 1.6.6 — 2026-12-25

### Fixed / Changed

- Package split submodules (`generate_parts`, `slide_plan_parts`, `sources_parts`) into Folovo wheel via explicit `packages` and `package-dir` mappings; lightweight `folovo.fast_cli` entry serves probes with dynamically resolved version and delegates real commands to `folovo.cli`.
- Clarify MCP stage=draft schema guidance (`markdown` field and `host_context_revision`); decompose generator, slide-plan and sources modules with public facades preserved.

### Verification

- Wheel content and clean-install profile command verified; Folovo offline suite passes.

## 1.6.5 — 2026-12-25

### Added

- Packaged Folovo skill and reference files inside the wheel (`folovo._skills` and `folovo._skills.references`) with explicit package lists and offline discovery support; `fact_packs` sharing improvements and new host-open / MCP repair tests.

### Fixed

- MCP parameter validation for platform tools and local `offline doctor` checks; WeChat SVG overflow audit compatibility guard across older ovo-lab pins; `research.py` / `cli.py` / `platforms.py` repair alignment and deck_studio test stabilization.

### Verification

- Standalone CI Python 3.9 and 3.12, Windows smoke, shared-consumer, clean-install and font smoke suites pass.

## 1.6.4 — 2026-12-23

### Fixed

- Scientific fact packs synchronize by source project and claim ID: changed claims and boundaries replace the active item, explicit exclusions retract stale evidence from future prompt packs, unchanged replays are idempotent, and old items remain in local history.
- Learned voice rules now reach both draft and platform-adaptation prompt packs.
- Studio media bindings resolve `asset_id` references and verify final embedded bytes per slide and before/after role. Missing, stale, swapped or rootless media produces only a preview; successful publication atomically replaces the previous deck.

### Changed

- Require `ovo-lab>=1.8.4` for final-media verification and revision-safe atomic publication.

### Verification

- 340 unit tests pass (15 conditional skips), including second-sync retraction, unchanged replay, cross-project identity, stale/missing media, last-good preservation and swapped before/after roles.

## 1.6.3 — 2026-12-22

### Fixed

- Require the published `ovo-lab>=1.8.3` shared layer and pin CI/release verification to 1.8.3 so `direct_deck(preferences=...)`, learned palette selection and editorial lookbook routes execute against the intended APIs.
- Assert the installed shared distribution version and `direct_deck` signature before the release test suite, preventing an old resolved dependency from producing a false release candidate.

### Verification

- Clean installation of PyPI `ovo-lab==1.8.3` and the Folovo 1.6.3 wheel passes all 331 tests (15 conditional skips), MCP `tools/list`, and the private-data guard.
- A six-page Stage Keynote HTML generated from those installed wheels passes real browser navigation, replay, step-build, before/after dragging and scenario metric morphing; no PPTX is generated.

## 1.6.2 — 2026-12-22

### Added

- **Apple Keynote-Grade Page & In-Slide Motion (`ovo-lab>=1.8.2`)**: Ships 60fps directional overlapping slide transitions (leaving slide recedes in depth while entering slide glides in smoothly, zero black-flash cuts), top 2px Keynote progress bar, 4-beat in-slide choreographed builds across all 21 routes (mask-lift display headlines, 75ms staggered item cascades, stage depth glide, smooth rolling hero metrics), `R` replay hotkey, and `B` (`逐条 B`) on-click step-build toggle — 100% offline/CSP-safe and bypassed in `?hud=0`/PDF print.
- **10 Avant-Garde Fashion Poster & Scenario Deck Routes (`ovo-lab>=1.8.2`)**: Connects all 12 style archetypes (adding `brutalist-luxury-poster`, `japanese-zen-editorial`, `cinematic-campaign-lookbook`, `swiss-modular-press`) and 21 routes (`poster_manifesto_cover`, `editorial_asymmetry`, `lookbook_bleed`, `colophon_poster`, `editorial_index_toc`, `zen_vertical_cover`, `cinematic_photo_overlay`, `monolith_stat_hero`, `swiss_bento_editorial`, `editorial_timeline_spine`) across CLI, MCP (`folovo_export(format="studio_directions"|"studio")`), and `skills/folovo/SKILL.md`.
- **Dynamic 23-Palette Fashion Activation & Learned Taste Integration (`folovo/design.py`, `folovo/deck_studio.py`)**: Replaces hardcoded `"executive-editorial"` defaults across `slide_plan.py`, `deck_render.py`, `delivery.py`, and `renderers/slides.py` with `design.resolve_default_theme()`, automatically loading `my-taste-learned.json` preferences and supporting `--studio-directions --topic`.

### Fixed & Hardened

- **Editable Studio PPTX Parity (`folovo/renderers/studio_pptx.py`)**: Passes learned taste preferences into `art_director.direct_deck()` so HTML and PPTX lock the exact same palette/style, respects 0px sharp architectural geometry (`sharp_mode`), and natively renders `editorial_index_toc` (`chapters`), `monolith_stat_hero`, `editorial_timeline_spine` (`milestones`), and `colophon_poster`.
- **Visual Evaluator Accuracy (`folovo/visual_eval.py`)**: Adds `chapters` to recognized content keys and checks planned routes from `stage_3_page_routes` so 2-note editorial lookbook spreads (`lookbook_bleed` / `gallery_spread`) do not falsely trigger `interactive_stage_crowding`.
- **File-Size & MCP Budget Guards**: Keeps `folovo/slide_plan.py` under its 986-line ratchet (`983` lines) and `folovo/mcp.py` well under its 800-line ceiling (`785` lines, fixed 12-tool surface).

### Verification

- Full Folovo offline unit test suite (331 tests), private-data guard (`--tracked`, 0 findings), JSON-RPC MCP `tools/list` (12 tools), editable PPTX evaluation (`PASS`), and headless Chrome multi-direction PNG visual QA (33 rendered slides across 6 fashion/editorial worlds, `0 error`) pass.

## 1.6.1 — 2026-12-22

### Added

- **Stage Keynote Automated Motion Strategy (`docs/03-表达与演示产品策略-v1-20261222.md`, `ovo-lab>=1.8.1`)**: Codifies three delivery modes (`stage_keynote`, `executive_read`, `qa_sandbox`) across Art Director, Studio Deck, CLI, MCP, and `SKILL.md`. Stage presentations default to `layout="keynote_motion"` (34/66 minimal narrative + full visual stage) with effortless automated motion (`frame_scrubber` 60fps Canvas spherical 360° auto-pan & smooth sequence glide, `before_after_slider` auto-sweep wipe, zero-slider `scenario_morph` rolling numbers) and auto-dimming chapter navigation (`←/→`, `F`, `N`).
- **Anti-Simulation-Lab Visual Guardrails (`folovo/visual_eval.py`)**: Automatically catches `simulation_lab_on_stage` (3+ manual sliders outside `qa_sandbox`), `interactive_stage_crowding` (multi-card clutter crowding a motion stage), and `manual_controls_on_stage` (`autoplay=False`/`minimal=False` in `stage_keynote`), while allowing pure `keynote_motion` cinema sequences.
- **Anti-AI-Slop Visual Direction Presets & Frameless Exhibition Grammar**: Exposes `studio_directions` (`architectural-monograph`, `avant-garde-exhibition`, `haute-couture-magazine`) and `--frameless` mode alongside `presentation_policy()`.

### Verification

- Full Folovo offline unit test suite (329 tests), private-data guard (`--tracked`), JSON-RPC MCP `tools/list` smoke check, and headless Chrome Keynote motion audit (`0 error`) pass.

## 1.6.0 — 2026-12-22

### Added

- **Native Interactive HTML Presentation (`ovo-lab>=1.8.0`)**: Studio Decks (`folovo deck --studio` / MCP `folovo_export(format="studio")`) now compile three declarative, 100% offline, CSP-safe interactive widgets (`before_after_slider`, `param_simulator`, `frame_scrubber` including `mode="panorama"`) into a single self-contained HTML deck with zero external network dependencies (`connect-src 'none'`), fullscreen (`F`), speaker notes drawer (`N`), touch swipe navigation, and pre-rendered initial values for static PDF/print fidelity.
- **Real-file SHA-256 media binding verification (`--media-binding` / MCP `media_binding`)**: `folovo deck --studio` and `folovo_export(format="studio")` validate `ovo.media-binding/1` manifests against actual local media bytes on disk (blocking missing files, hash mismatches, path traversal, symlink escapes, and slide/shot mismatches) before shipping.
- **Studio catalog & visual evaluator updates**: `studio_catalog()` exposes `interactive_widgets`; `folovo/visual_eval.py` recognizes `interactive` slides as non-empty content; `skills/folovo/SKILL.md` documents the interactive presentation workflow.

### Verification

- Full Folovo offline test suite (327 tests), private-data guard (`--tracked`), JSON-RPC MCP `tools/list` smoke check, and real headless Chrome layout audit (`0 error`) pass.

## 1.5.3 — 2026-12-18

### Repository history

- The account operating workspace removed from the tree in v1.5.2 was purged from all repository history on 2026-12-18 (`git filter-repo`), and the published tags v1.1.1–v1.5.3 were re-pointed to the rewritten commits. The package contents are unchanged (tree-identical); only commit and tag identifiers differ. The pre-rewrite mirror and commit map are kept outside the repository.

### Added

- **Fact-pack intake (CORE-174)**: `folovo add-fact-pack PROJECT --path PACK.json` ingests a `resovo.scientific-fact-pack/1` as evidence; every fact keeps `scope`, `conditions`, `evidence_classes` and `limitations`, only supported/verified claims enter the pool, and a pack without boundary fields is rejected as a whole.
- **Private-data guard (FOL-171)**: `scripts/check_private_data.py` (`--tracked` in CI, `--staged` via `.githooks/pre-commit`, `--history` for audits) blocks account workspaces, credential files, local databases/exports and secret patterns; findings name the rule and path only. The account workspace removed in v1.5.2 remains readable in tags v1.1.1–v1.5.1; rewriting that history is a separate owner decision.

## 1.5.2 — 2026-12-17

### Changed

- **Repository Hygiene**: removed private account operational drafts (`讯智算公众号/`) from the public Folovo repository while keeping all 12 MCP tools, Studio Deck/PPTX pipeline, and risk-tiered delivery contracts intact.

### Verification

- Full Folovo offline unit test suite and JSON-RPC MCP `tools/list` smoke check pass.

## 1.5.1 — 2026-12-15

### Fixed

- **FIX-03 Monotonic Risk-Tier Floor** (`folovo/risk_delivery.py`): `direct_deliver()` always computes `baseline_risk_tier = classify_content_risk(...)` first and prohibits downgrading via explicit `risk_tier` (escalation only).
- **FIX-04 Strict Separation of Authorization, Independent Review, and External Receipt** (`folovo/risk_delivery.py`): removed mapping of `has_signed_auth` onto `has_independent_review` and `has_external_receipt`; separated `draft_delivered` from `external_published` and blocked `external_publish=True` without a verified external execution receipt from Growovo Action Gateway.

### Verification

- Full Folovo unit test suite passes including FIX-03 and FIX-04 gate-separation regressions.

## 1.5.0 — 2026-12-15

### Added

- **FOL-01 Risk-Tiered Low-Friction Delivery** (`folovo/risk_delivery.py`, `folovo/modes.py`): integrates `ovo_acceptance.risk_policy` (`low`/`standard`/`elevated`/`high`) so low-risk internal drafts and decks deliver editable artifacts immediately without blocking confirmation ceremonies while preserving evidence and HMAC approval gates for elevated/high risk. Adds `FileLock` atomic writes to `folovo/watch.py`.
- **FOL-02 My Voice / My Taste Incremental Preference Learning** (`folovo/preference_learning.py`): local portable preference store with deterministic edit diffs, rollback, and strict isolation between `personal_preference`, `objective_fact`, and `domain_rule`, exposed via `folovo_editorial_memory`.
- **FOL-03 Studio & PPTX Real Visual Evaluation** (`folovo/visual_eval.py`): evaluates 3-stage Art Director coherence, HTML deck review, and real `.pptx` OOXML editability/font floor/title parity.

### Verification

- 319 unit tests pass; MCP surface remains fixed at 12 high-level tools.

## 1.4.0 — 2026-12-14

### Added

- **3-Stage Creative Director API** (`folovo.design.direct_deck(spec)` via `ovo-lab>=1.4.0`): explicitly reasons **Stage 1 Content → Style Archetype** (6 archetypes) → **Stage 2 Style → Single Unified Palette + WCAG-AA Same-Hue Tonal Ladder** → **Stage 3 Palette → 8 Architectural Page Routes** (`split_band_cover`, `color_band_thesis`, `frameless_stage`, `big_stat_canvas`, `editorial_table_split`, `full_bleed_diagram`, `editorial_columns`, `manifesto_closer`), guarded by `route_monotony`.
- `folovo.deck_studio.studio_catalog()` now exposes all 6 `styles` and 8 `routes` alongside the 36 curated palettes and 26 SVG visuals.

### Changed

- **Editable Studio PPTX Exporter** (`folovo/renderers/studio_pptx.py`): upgraded to consume `art_director.direct_deck(spec)` so PowerPoint decks keep ONE unified palette across all slides and render native full-bleed left tonal bands (`band_bg` / `band_ink` / `band_accent`) on `split_band_cover`, `color_band_thesis`, and `manifesto_closer` slides.
- Updated `skills/folovo/SKILL.md` (286/300 lines) with the 3-stage Art Director workflow.
- Requires `ovo-lab>=1.4.0`.

### Verification

- `python3 -m unittest discover -s tests` (305 tests passing).
- Rebuilt and Chrome-DOM-audited 3 flagship Studio BPs (34 slides total, HTML + PDF + editable PPTX): all `PASS` (0 error / 0 warning).

## 1.3.0 — 2026-12-14

### Added

- **Unified Single-Tone Palette Discipline**: Studio decks now default to `rhythm="unified"` (single cohesive palette family per deck, preventing jarring dark/light jumps and multi-palette drift), guarded by `palette_drift` in `ovo.deck-review/1`.
- **26 Content-Native Domain SVG Visuals** (via `ovo-lab>=1.3.0`): adds `receipt_audit`, `trust_boundary`, `spatial_projection`, `feedback_loop`, `protocol_sequence`, `gantt_schedule`, `fanout_architecture`, `metric_matrix`, and token-interpolated bespoke `svg`, guarded by `visual_kind_overuse` against repetitive generic templates.

### Changed

- Updated `skills/folovo/SKILL.md` (286/300 lines) with single-tone palette and content-native SVG authoring rules.
- Requires `ovo-lab>=1.3.0`.

### Verification

- 304 tests pass (15 skipped); MCP surface stays at 12 tools; all 3 flagship BPs pass Chrome DOM audit with 0 errors and 0 warnings.

## 1.2.0 — 2026-12-14

### Added

- **Folovo Studio Deck Engine** (`folovo/deck_studio.py`, `folovo deck --studio/--studio-catalog/--pptx/--animate-pptx`, `folovo_export format="studio"|"studio_catalog"`): 13 full-height balanced 16:9 slide layouts (including `cinema_dashboard`) with built-in Chrome layout inspection, PDF export, and editable PowerPoint export (`folovo/renderers/studio_pptx.py`).
- **36 Curated Palettes & Art Director** (`folovo/design.py`): integrates all 36 palettes from `ovo-lab>=1.2.0` (low-saturation quiet luxury, haute-couture tri-color, darkroom clash, and WGSN 2026 systems) plus `recommend_design()` Industry × Purpose routing.
- **Procedural SVG & Media Pipeline** (`folovo/media.py`, `folovo media render`): 32 inline icons and 18 procedural SVG visual primitives (including broadcast-grade 4D `band_timeline`, metallic gradient `spotlight_bars`, Bloomberg-style `cinematic_trend`, 3D `isometric_stack`, `radar`, `funnel`, `before_after`, and `terminal`/`dashboard` mockups) with deterministic 2× PNG, looping GIF, and optional MP4 rendering.

### Changed

- Upgraded built-in deck component renderer (`folovo/deck_render.py`) to emit Studio-grade HTML cards, typography, and SVG visuals.
- Requires `ovo-lab>=1.2.0`.

### Verification

- 304 tests pass (15 skipped); MCP tool count stays at 12; `SKILL.md` stays within line budget (286/300).

## 1.1.2 — 2026-12-13

### Fixed

- Isolate the voice/taste environment in the writing-engine identity test, so family CI with `MYVOICE_HOME` set still binds the temporary home.

### Verification

- 302 tests pass (15 skipped).

## 1.1.1 — 2026-12-13

### Fixed

- `folovo media gif` resolves CJK fonts from `--font` / `FOLOVO_FONT`, platform paths and fontconfig; a missing font fails with the install hint. CI renders on Ubuntu, macOS and Windows.
- Declare `ovo-lab>=1.1.1` for the shared C-01 APIs.

### Verification

- 302 tests pass (15 skipped).

## 1.1.0 — 2026-12-12

### Fixed

- Sanitized custom CSS and blocked `</style>` escape, credential URLs and unsafe inline script CSP; added render provenance and strict CSP.
- Hardened document fallback links and Windows publication lock timeout.

### Added

- `folovo.contracts` C-01 document/proof builders and Askovo→Folovo / Folovo→Vidovo handoff contracts.

### Verification

- 292 tests pass (14 skipped); XSS/CSP, split voice/taste and contract tests pass.

## 1.0.0 — 2026-12-12

### Added

- Built-in DeckPlan/HTML/PPTX production, split My Voice / My Taste manifests, conservative HTML sanitization with CSP, and cross-platform publication locking.
- Shared `ovo_content.voice_modules` now reads independent `voice-manifest.json` / `taste-manifest.json` packs while keeping the combined manifest compatible.

### Changed

- Requires `ovo-lab>=1.0.0`; release workflow pins the shared layer to 1.0.0.

### Verification

- 290 tests pass (12 skipped); Windows smoke job added; local card/PPTX/HTML checks pass.
- Boundary: early-preview content service; no L2/L3 or publication acceptance claim.

## 0.23.0 — 2026-12-12

### Added

- `folovo/wechat_compat.py`: one reusable home for the WeChat editor compatibility layer (list markers, quote→section, table/pre width exemptions, code resets, local image decoding, SVG wrapper, multi-image grid) plus `WECHAT_COMPAT_PROFILE`.
- Shared `ovo_content.frontend_compat.audit_wechat_html` now reports `wechat_list_marker_missing`, `wechat_table_ignore_width_missing`, `wechat_code_ignore_width_missing`, `wechat_blockquote_double_bar` and `wechat_smil_paused` in addition to the existing editor checks.
- `folovo media gif` CLI and `folovo/media.py`: build the looping click→reveal GIF fallback for clients that do not execute SMIL. Optional `gif = ["Pillow>=10"]` extra; a clean core install fails with an install hint.

### Changed

- `folovo/renderers/wechat.py` is now a thin theme-aware projection over `wechat_compat`; private aliases remain for callers that patched the renderer internals.

### Verification

- `tests/test_wechat_svg_mermaid_grid.py` (8), `tests/test_media_gif.py` (2, skipped without Pillow), and shared `tests/test_visual_and_compat.py` (6) pass.
- Full offline suite and the shared ovo-lab suite pass; real-editor paste/QR checks remain manual.

## 0.22.0 — 2026-12-11

### Added

- ` ```svg ` fenced blocks: inline SVG (including SMIL `animate` / `animateTransform`) is sanitized, keeps `viewBox` / `preserveAspectRatio`, and is wrapped with `data-ignore-width` plus a `max-width:100%` reading column for WeChat.
- ` ```mermaid ` fenced blocks: rendered through the external `FOLOVO_MERMAID_RENDERER` command contract (stdin source → stdout SVG). A missing or failing renderer is an explicit `ValueError`; the product never fakes a diagram.
- Consecutive standalone images become a 2–3 column WeChat grid (`data-ignore-width`, fixed table layout); single images stay a `<figure>`.

### Verification

- `tests/test_wechat_svg_mermaid_grid.py` covers SVG sanitization/motion, Mermaid success/missing/failure, and 2 / 4 image grids under both the core fallback parser and the `.venv` editions install.
- Local simulation: `svg-grid-test.md` (SVG interaction + Mermaid + 4 images) reaches 0 error / 0 warning; the full offline suite passes.
- 2026-12-11 real-editor paste (draft `SVG 互动与多图网格实机验收`): SVG motion, Mermaid SVG and the 2-image grid render; the table-level `data-ignore-width` removed the structure-check overflow warning. Reader preview QR is open; publishing was not executed.
- 2026-12-12 reader test: SMIL click/autoplay is not executed in the tested WeChat client, so inline tap-to-reveal SVG stays static. The documented fallback is GIF/WebP for motion (lab `click-interaction.gif`) or an H5/mini-program link for true interaction; `svg` blocks remain for static diagrams.

## 0.21.1 — 2026-12-11

### Fixed

- 公众号渲染器会先 URL 解码本地图片路径，中文文件名也能内联为 data URI；blog / slides / PPTX 同步修复。
- 列表显式写入 `list-style-type` 与 `padding-left`，粘贴到公众号后项目符号不再被编辑器重置。
- 表格与代码块写入 `data-ignore-width`，表头和单元格使用 `word-break: keep-all`，窄屏改为横向滚动而不是逐字换行。
- `<blockquote>` 转为 `<section>`，避免微信自带灰色竖条与主题竖条重叠；代码块重置 justify / letter-spacing，保持左对齐。
- `tests/test_multiformat_visuals.py` 覆盖中文图片路径、列表符号、宽度豁免与代码块样式。

### Verification

- `python3 -m unittest discover -s tests`：280 passed（core 安装 12 skipped；`.venv` editions 6 skipped）。
- 本地公众号模拟：故事稿、48.7K 字研究报告（9 表 + 1 图）与混合稿（引用 / 列表 / 代码 / 表格 / 图片）均 0 error / 0 warning。
- 2026-12-11 已在真实 mp.weixin.qq.com 编辑器粘贴验收（草稿 `公众号前端验收测试`）：标题、列表、引用、表格、代码、图片上传、脚注和来源框正常；扫码阅读页预览未完成。

## 0.21.0 — 2026-12-11

### Added

- Unified deck page contract (`ovo.deck-plan/1`) connecting `slide_plan.py` and `renderers/slides.py`: `plan_from_brief()`, `plan_deck_from_document()`, built-in HTML and editable PPTX rendering via `render_builtin_deck()` / `export_deck(..., renderer="builtin")`, and real `ovo.deck-review/1` verdicts for `editions`.
- Added `deck_workbench.py` (`folovo delivery audit|diff`), `editorial_policy.py`, multi-format visual renderers (`renderers/{blog,pptx,slides,wechat}.py`), and the 12-tool unified MCP surface.

### Changed

- Migrated blind review CLI to `ovo-eval`, routed HN acquisition through `ovo_runtime.acquisition`, rendered HTML decks through `ovo_content.slide_renderer` without external executables, adopted declarative `my-taste` design packs, and switched telemetry to shared `ProductTelemetry`.

### Verification

- Full suite: 277 passed (12 skipped); `.venv` editions/PPTX/deck suite: 81 passed (1 skipped).

## 0.20.3 — 2026-12-10

### Added

- Content workflow events carry one stable `content_task_id` (`ct_…`) from research through export and delivery, distinct from `project_id`. Timeline, topic, outline, draft, review, export and delivery events can be grouped into the same content task.

### Verification

- Full suite: 261 passed, 7 skipped.

## 0.20.2 — 2026-12-10

### Fixed

- `load_run` no longer references `selected` or emits a discovery event; `folovo show` reads an existing run safely.
- `content.source.discovered` is emitted by `run_sweep`, where discovery actually happens.
- MCP tool calls carry an explicit attempt ID.

### Verification

- Full suite: 260 passed, 7 skipped; new `load_run` regression covers `folovo show`.
## 0.20.1 — 2026-12-10

### Added

- Markdown, HTML and R2P export emit `content.export.completed` with the artifact format.

### Verification

- Full suite: 259 passed, 7 skipped.
## 0.20.0 — 2026-12-10

### Added

- Signal discovery, research, topic generation/selection, outline generation/confirmation, draft generation and review now emit content-chain events.
- MCP `tools/call` and CLI startup emit per-invocation lifecycle events.

### Verification

- Full suite: 259 passed, 7 skipped.
## 0.19.0 — 2026-12-10

### Added

- Delivery Ready, blocked, accepted and rejected transitions emit `delivery.*` / `capability.blocked` events under the outcomes scope. Ready remains a product judgment; accepted and rejected remain separate user facts.
- Capability fallbacks emit `capability.fallback` under the usage scope. The existing `ovo.capability-usage/1` JSONL and delivery ledger remain authoritative; the adapter is optional and fail-open.
- MCP `initialize` records `clientInfo` as declared host identity, never as authentication.

### Verification

- `tests.test_capability_log` and `tests.test_delivery`: 30 passed. The full suite passes (259 tests, 7 skipped).

## 0.18.0 — 2026-12-09

### Changed

- Final approval now requires a named human actor and a terminal confirmation. The approval record binds the review ID, review verdict, content hash, host-context revision and timestamp.
- MCP `folovo_approve` no longer records approval; it returns the terminal command for the named user to run. Approval is separated from ordinary agent tool calls.
- A review verdict outside `PASS` / `PASS_WITH_GAP` requires `--allow-unchecked` and a recorded exception reason; `FAIL` is always refused.
- Shared content artifacts carry the same approval object. Growovo checks the approver, channel, verdict, exception, content hash and cited review before accepting a handoff.

### Verification

- The full offline suite passes (257 tests, 7 skipped), including named approval, exception and MCP-refusal cases. No real named approval, publishing outcome or adoption is claimed by this release.

## 0.17.0 — 2026-12-08

### Added

- Delegated workflows can require topic and outline confirmation according to a declared editorial risk. Due managed projects return a fresh research query plan.
- Approved drafts export as shared content artifacts for Growovo, with approval, digest and task provenance.
- Editorial memory reads a named editor's verified adoption history and optional publication observations bound to the adopted artifact.

### Changed

- Delivery status keeps accepted drafts accepted and marks a changed accepted deliverable as stale.

### Scope

- Folovo remains in early preview. External editorial acceptance and publishing outcomes are evaluated separately.

## 0.16.1 — 2026-12-07

### Fixed

- Compress the Folovo Skill back under the family 300-line budget after adding the collaboration-mode section. The mode and watch behavior is unchanged; only the prose is tighter.

### Verification

- Skill budget, schema registration and the capability declarations pass. No runtime behavior or claim changes in this patch.

## 0.16.0 — 2026-12-07

### Added

- **Host planning in the content workflow.** `folovo next --planning` and MCP `folovo_next(planning=...)` expose current facts, open actions and a saved decision. The host returns `plan / wait / stop` with a reason, alternative, revisit condition and phases; stale basis, unavailable choices, same-phase conflicts and unknown observations are rejected. A changed source, draft or review invalidates the saved choice and returns the project to `awaiting_host`.
- **Delegated content modes.** `folovo mode <project> copilot|delegated|managed` changes who confirms the topic and outline only. The task card, final approval, evidence sufficiency, platform limits and number checks remain identical in all three modes.
- **Explicit due-project watch.** `folovo watch create|status|run|pause|resume` reports due projects and their next action. It does not generate content, install a daemon or run in the background.
- **Surfaces and profiles.** MCP adds `folovo_mode`, `folovo_watch` and `folovo_profile` (38 tools); CLI, MCP and Skill share the same behavior. `core` / `professional` / `creative` install profiles can be checked with `folovo profile --require`.

### Verification

- The full offline suite passes, including CLI/MCP parity, mode routing, watch state and changed-input invalidation. Folovo remains early preview; no external publication, customer acceptance or delegated-service claim is made by this release.

## 0.15.3 — 2026-12-05

### Fixed

- Creative rendering works with the published My Taste `main` as well as newer local checkouts: blank page themes are omitted instead of rejected, and only manifest-declared renderer executables are used.
- Folovo validates named themes before invoking an external renderer and normalizes creative `page_modes` in the render manifest when the upstream renderer leaves them as `standard`.
- The full 232-test suite passes with both the local and published-upstream My Taste paths. No evidence, delivery or adoption gate is relaxed.

## 0.15.2 — 2026-12-05

### Fixed

- Shared acceptance and content discovery accepts both `ovo-lab/` and legacy `ovo-acceptance/` checkouts, preferring the current name. Existing old-layout worktrees can still load capability logging and platform knowledge.
- Product behavior, evidence gates and delivery state are unchanged.

### Verification

- 232 offline tests pass; CLI, MCP and version smoke checks pass.
- Folovo remains early preview; no delegated-service, L2/L3 or adoption claim is added.

## 0.15.1 — 2026-12-03

### Fixed

- Compatibility with `ovo-lab==0.10.1` and the current public `ovo-lab` main: when the shared deck reviewer lacks `discharge`, stable finding ids or text-block collision review, Folovo now supplies local fallbacks. This keeps the v0.15.0 page contract and waiver behaviour working without requiring an unreleased shared layer.
- Findings without an id receive a stable `code@deck#...` id; text-block collisions are checked locally when the shared reviewer does not report them; per-finding `audit_waivers` are matched and recorded by the same id.
- This release fixes the v0.15.0 CI failure (`module 'ovo_content.deck' has no attribute 'discharge'`) and is the version to use.

### Verification

- 232 offline tests pass with the local shared layer, with `ovo-lab==0.10.1`, and with a fresh clone of `roy-tong/ovo-lab` main.
- The compatibility paths are exercised by the existing page-contract, label/block collision and audit-waiver tests.

## 0.15.0 — 2026-12-03

### Added

- **Design plan before rendering.** `delivery request` now writes `theme` and `design_plan` (`folovo.design-plan/1`) into `design_request.json`: 4–8 design primitives selected from `folovo/design_primitives.json`, a named My Taste theme, renderer-specific degradation and motion limits. DOCX/PDF plans exclude motion; only HTML may use a sticky primitive, capped at 1.5 viewports.
- **Page contract at creative planning time.** `creative-plan.json` now states the three fields every page must carry into review: printed `label`, `metrics` (value, unit, label, scope, source) and measured `blocks`. This is a request to the host, not a post-hoc rejection.
- **Organisation-table review.** The quality gate calls the shared `ovo.table-review/1` when `ovo_content.tables` is installed: vendor, platform, account and competitor tables need a role column and a source/link column, with a fixed role vocabulary.
- **Deck review can name the page the reader sees.** Measured `label` values, text-block rectangles and metric bindings survive into `ovo.deck-review/1`; text collisions, printed labels and metric scope are checked instead of inferred from array indexes.
- **Per-finding waivers and revision diff.** Findings have stable IDs; `audit_waivers` must name the finding and a reason. `deck diff` reports resolved, persisting and new findings, and distinguishes moved pages from removed pages.

### Fixed

- My Taste creative briefs accept the six named themes plus legacy `light/dark` aliases, and write the named root theme into `data-theme`. Per-page `light/dark` overrides still work without replacing the root tokens.
- `render_creative.py` now has `--manifest-out` and `--theme`, writes `my-taste.creative-manifest/1`, and is listed as a document-renderer executable. Folovo selects it for pure creative briefs and keeps `render_deck.py` for mixed decks.
- Mixed decks no longer fail when a standard page leaves `theme` blank; blank inherits the root theme. The creative manifest records `custom` page modes and the final HTML path instead of the staging path.
- The Folovo host fallback shell uses My Taste theme tokens when available instead of hard-coded dark colors; it remains an explicit fallback.

### Verification

- 232 offline tests pass (one skip): 21 delivery tests, page-contract/label/block/waiver tests, six-theme rendering, pure and mixed creative paths, design-plan format and fallback checks.
- Pure creative uses `render_creative.py` with `page_modes=["custom"]`; mixed decks use `render_deck.py` with `["standard","custom"]`; both write a manifest whose HTML path points at the final file.
- `python3 -m ovo_content boundary check` and `language check` pass for the research report that documents this round.

## 0.14.1 — 2026-12-03

### Fixed

- A standalone Folovo install now reads a local My Taste `manifest.json` when `ovo_content` is not importable. The fallback uses the same schema, path-containment and SHA-256 checks as the shared reader, so `FOLOVO_MYTASTE_HOME` is no longer silently ignored.
- The release and test workflows install `ovo-lab==0.10.1`; shared-reviewer tests skip with a named reason when the layer is absent instead of reporting a product failure.

### Verification

- 212 offline tests pass with the shared layer (one existing skip).
- 212 offline tests pass without the shared layer in a copy that has no sibling `ovo-lab` checkout (28 explicit shared-layer skips).

## 0.14.0 — 2026-12-03

### Added

- **Immutable delivery snapshot.** `delivery ready` binds project/content revisions, HTML and PDF SHA-256, coverage-check and design-check hashes, and required formats. Any later content or file change makes the state `ready_stale`; acceptance then needs an explicit recorded exception.
- **One delivery event ledger.** Ready, blocked, accepted and rejected append to `delivery_events.jsonl`; false-Ready, pending rate, reviewed error rate and direct adoption rate derive from the same ledger.
- **Metric-value binding.** Structured facts (`metric`, `value`, `unit`) are checked against the nearest metric in the rendered text; a swapped metric/value pair fails. Without structured facts the QA status is explicitly `passed_existence_only`.
- **Unified creative rendering.** The creative path uses the My Taste renderer when available and records `page_modes`; the host shell remains an explicit fallback with a reason.

### Fixed

- `record_acceptance` refuses a stale or mismatched artifact unless the caller records a human exception with a reason.
- Required PDF delivery blocks Ready when the PDF or its check is missing.
- `knowledge.overlay()` records `applied_rules` so the rules that actually changed a platform profile are traceable.

### Verification

- 212 offline tests pass (one existing skip); metric-binding, delivery snapshot and creative-rendering regressions are included.
- Real BP delivery, independent visual review and customer adoption remain outside this release claim.

## 0.13.1 — 2026-12-03

### Fixed

- Product-side deck measurement now reports the rendered theme (from `data-theme` or the computed background luminance) and the actual item count (elements marked `data-deck-item`, or direct children of `data-deck-items`). `ovo.deck-review/1` therefore catches per-page light/dark alternation and title-count mismatches from the rendered HTML instead of trusting host declarations.
- A title or claim that promises a count but has no measured item count is now `UNCHECKED` with `claim_counts` named, instead of receiving a PASS it did not verify.

### Verification

- 155 offline tests pass; the F-S08/F-S09 history-regression cases pass 7/7 and 6/6 checks.

## 0.13.0 — 2026-12-03

### Added

- **Professional delivery loop.** `folovo delivery` adds content coverage, independent `coverage-gold` comparison, narrative spine/page intents, production-path selection, design requests, product-side browser measurement, design checks, PDF checks, Ready/Accepted and false-Ready. Ordinary articles and one-off drafts are not forced through the deck loop.
- **Hardened blind evaluation.** Every candidate now requires a separate authorized original and blinded rendition. Public packets use neutral relative names; originals, dual hashes and mapping stay private. Reviews are coordinator-anchored before reveal, visual evidence is copied and revalidated from private storage, reveal/report/adoption derive from verified records, and direct adoption compares the used artifact with the verified original hash.
- **Explicit host-context mutations and dependency invalidation.** `/2` supports whitelisted `patch` / `replace` / `remove`; product fields enter prompt packs, effective changes increment a revision, stale responses and approvals are rejected, and `next` returns to the earliest affected generation stage.
- **Actual My Taste identity.** Writing Engine, Creative Direction and Document Renderer are resolved through the manifest, with full module/entry/executable hashes. Renderer output must be newly created, non-empty, manifest-matched and re-hashed after execution.

### Changed

- Direct polish confirms only the task and final draft; it does not invent research, topics or an outline.
- MCP now exposes 35 tools, adding `folovo_delivery` alongside the existing evaluation and deck surfaces.
- Creative HTML remains host-attributed and `pending_visual_qa`; no PPTX is shipped.

### Verification

- 196 tests, CLI/MCP smoke, `twine check`, isolated wheel smoke, website declaration gates and a real My Taste 2.6.0 integration pass. The repository-level blind-review harness remains `not_run` without an actual independent reviewer and adopted artifact.

## 0.12.0 — 2026-12-02

### Added

- **Deck quality contract.** Deck export now returns a shared `ovo.deck-review/1` report and writes `deck-review.json`: claim counts vs rendered items, type-size floor, per-page text budget, light/dark flip rate, stage centering and safe area, measured page/column fill, card mid-gaps, footer overlap, broken media, narrative beats (investor ten beats / product seven-node chain), chart coverage, source-anchor coverage, spine order and evidence-boundary placement.
- **Measured layout.** The creative shell owns a fixed 16:9 canvas and a centered stage; after load it exposes `window.__deckLayout` with per-page content box, weighted body font, overflow, left/right region stats, card gaps and footer position. A creative deck without measurements is `UNCHECKED`, never `PASS`.
- **Deck revision diff.** `ovo_content deck diff old.json new.json` (CLI) lists removed, added and changed pages, claims, roles and item counts between two revisions.
- **Blind evaluation.** `folovo/evaluation.py` implements prepare / submit / reveal / adopt / report for authorized artifacts: opaque packets, shuffled order, hash-bound reviews and a private mapping; CLI and MCP expose the same lifecycle. A producing agent cannot certify its own output.
- **Business language in generation and review.** Draft generation prompts and review now apply the shared business-language rules; internal artefact names fail review, while AI filler, translationese and slogans are reported.

### Changed

- The evidence boundary is one compact page at the end; body pages carry the argument instead of repeating “未验证 / 不证明”.
- Creative deck submissions with error-level findings are refused unless the host records an `audit_acknowledgement`; the reason is stored with the deck.
- MCP exposes the evaluation tools and the deck review summary alongside the existing deck tool.

### Fixed

- Deck overflow is measured while the page is laid out, not after it is hidden; pages that are taller than the canvas are reported instead of passing silently.
- A creative deck with no measurements no longer receives a free PASS; the result names the unchecked dimensions and how to measure them.

### Verification

- 136 unit tests and MCP `tools/list` pass. A synthetic shell was measured in Chrome: region fonts, card gaps, footer overlap, broken media and overflow were reported as designed. A previously rejected 34-page BP replayed as `FAIL` on measured typography and fill; that replay is a capability check, not a customer acceptance.

### Boundary

- The deck review is mechanical. It does not judge composition, narrative quality or whether a claim is true; PASS is not a design review.
- Blind evaluation requires an actual independent human reviewer; no such review has been run for a real customer artifact in this release.
- No customer adoption, payment or external acceptance is claimed.

## 0.11.1 — 2026-12-01

### Fixed

- Direct polish can generate from the user's original text without an O1 outline; `next` routes it to draft/review instead of forcing research, topics and outline. Citation IDs are excluded from original-text number reconciliation. Full article evidence and outline gates remain.
- Newsletter fallback preserves the full draft instead of dropping section bodies.

### Verification

- 96 tests and MCP `tools/list` pass on the rebased release candidate. Human approval, direct-use adoption, L3 and L4 remain unverified.

## 0.11.0 — 2026-12-01

### Added

- **Open host workflow.** Sufficient existing material can enter directly at the needed capability. Polish projects accept a host draft and route to review instead of repeating research, topics and outline. MCP now exposes `folovo_context` and `folovo_apply` alongside the CLI.
- **Creative Direction production.** Creative export produces a sourced planning contract and accepts host-designed free-form pages through `--creative-file` or MCP, generating actual HTML while preserving pending visual QA and human signoff.
- **Shared runtime consumption.** Document parsing, web/RSS acquisition and compiled platform policy are consumed through the optional OVO Lab runtime; local fallbacks remain explicit.

### Fixed

- Host context accepts only registered nested fields and invalidates only affected downstream artifacts when the audience, platform or other task inputs change.
- Polish review no longer imposes research coverage, article minimum length or citation requirements. Numbers are reconciled against the original text; added, removed or changed numeric counts fail. Maximum platform length and human approval remain.

### Verification

- 91 tests pass. A fresh Codex session reaches PASS/approve after the quality-gate fix; a three-page synthetic HTML deck was browser-checked. These are functional fixtures, not customer adoption or accepted commercial work.

## 0.10.0 — 2026-12-01

### Added

- **Intent routing.** `routing.py` classifies polish / opinion / hot-take / deep article / report / BP and sets the minimum workflow tier; an explicit `--intent` overrides the tier, and every tier still runs the same quality gates.
- **Host context and host submissions.** `host_context.py` and `folovo context` apply task-scoped host context without re-asking; `folovo apply --host/--model/--session` records submission provenance and a payload hash.
- **Open host actions.** `agent.next_step()` keeps `next_tool`/`next_command` and adds `recommended_actions` (host_reasoning / host_search), `optional_actions`, `required_user_decisions` and `acceptance`.
- **Shared knowledge bridge and capability log.** `knowledge.py` reads the ovo_content platform pack when available and records fallback; `capability_log.py` writes `ovo.capability-usage/1` records.

### Changed

- Deck export uses an approved platform variant when present, catches renderer timeout, records renderer identity and keeps the structural-draft boundary.
- Xiaohongshu adaptation uses the profile max (900), not a hardcoded 700.

## 0.9.0 — 2026-11-30

- Added an optional deck output for approved drafts: `folovo deck <project> [draft_id]` builds a five-page deck brief from the project title, selected topic, confirmed outline, evidence ledger, coverage gaps and review verdict, then calls My Taste's `registry/render_deck.py` to produce a self-contained static HTML deck and speaker notes.
- The deck keeps evidence IDs, source names and coverage gaps visible. It is explicitly a structural draft (`creative.mode = structural-draft`), not a finished brand deck; external BP/launch material still needs My Taste Creative Direction. It refuses an unapproved draft, a draft edited after review, or a project with no usable facts; it never invents a chart or fills a gap.
- If My Taste is not installed, the command still writes `deck-brief.json` and `deck.md`, returns `renderer: missing`, and reports the gap instead of pretending to render. Set `FOLOVO_MYTASTE_HOME` to the My Taste skill directory; no vendored design system.
- Added `folovo_deck` MCP tool, `deck` CLI command, `--no-render` / `--theme` options, `last_deck` project state, and an optional `next` hint after export.
- Added 5 deck tests (26 total): brief mapping, unapproved draft rejection, missing renderer, fake renderer, and `next` hints.

## 0.8.0 — 2026-11-30

- Renamed the product from Topicovo to Folovo: package, CLI (`folovo`), MCP server (`folovo-mcp`), Skill directory, schema (`folovo/1`), environment variables (`FOLOVO_*`) and data directory (`~/.folovo`).
- No behavior change beyond the rename; includes the v0.7.1 approval binding and platform-variant fact-check fixes.
- Migration: move `~/.topicovo` to `~/.folovo`; replace `TOPICOVO_*` with `FOLOVO_*`; old `topicovo` commands are no longer installed.

## 0.7.1 — 2026-11-30

- Approval is bound to a review record: `approve` requires a review for the same draft ID whose `content_sha256` matches the current Markdown. A missing review, a review of another draft, or any edit after review/inspection blocks approval instead of silently passing.
- Platform variants get their own review (`reviews/<draft_id>.json`): dangling citations and number drift in a variant now fail the canonical review, the variant cannot be approved, and it is excluded from `export-draft` / `export-r2p` (recorded under `skipped_variants`). Exporting a platform with no variant raises instead of silently falling back to the canonical draft.
- Source independence counts original reports, not domains: `cluster_items` merges reprints/mirrors by canonical URL, content hash, cluster/duplicate markers and title similarity. `coverage` and `review` share the same grouping.
- Number checks compare normalized values and units (thousands separators, 千/万/亿, %, common measure words) instead of substring matching; years are checked separately and reported as warnings.
- Gap acceptance stores an evidence fingerprint; when the gap list or `items.jsonl` / `facts.jsonl` changes, the old acceptance returns `accepted_stale` and the project is blocked again.
- `next` detects a review that no longer matches the draft and routes back to `review`. 8 new regression tests (21 total).

## 0.7.0 — 2026-11-30

- Evidence gate before topics: external evidence (excluding the user's seed) >= 4, independent sources >= 3, and an official source for company/product/event seeds. `next` returns `stage=research` with gaps; `accept-gap --note` records an explicit user decision.
- `topics` and `apply topics` enforce the same gate, so the CLI, MCP and host-model paths cannot bypass it.
- Shorter search queries: sentence clauses are reduced to subject + intent (e.g. `人形机器人量产`, `AI 编程 Agent`), capped at 24 characters.
- Evidence items now keep `content_excerpt` (1500 chars); number checks compare against the excerpt instead of the 300-char summary and skip years and bare single digits.
- Platform hard limits: exceeding a profile's max length or max paragraph is now an issue (FAIL), not a warning; Xiaohongshu variants no longer append a citation block that pushed them over 900 chars.
- `add-sources --kind official|media|community` classifies host-found pages so company/product/event projects can satisfy the official-source requirement without a bypass.
- Added `topicovo_accept_gap` MCP tool and updated the skill with the evidence gate; 13 unit tests.

## 0.4.0 — 2026-11-30

- Content workflow: project workspace, open input (article/product/company/event/text), guided intake, task card, research expansion, evidence ledger, facts/entities/coverage.
- Topic and outline generation with human gates; deterministic fallback and optional model.
- Platform profiles for WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn and video; canonical draft + variants; platform fit.
- Quality gates: citation integrity, unsupported claims, number/quote checks, source diversity, platform fit.
- CLI and MCP content tools; Skill updated with guided-intake and four human gates.
- 5 core tests for seed detection, intake, end-to-end chain, platform fit and missing citations.

## 0.3.0 — 2026-11-30

- Project workspace, state machine, conversation/questions/answers/assumptions.
- Event/random-text input support; article extraction with optional bs4/lxml/pypdf.
- Research expansion reusing Signal sources; evidence IDs, facts, entities, coverage.
- Topic/outline generation (v0.3 scope).

## 0.2.0 — 2026-11-30

- Renamed the product from `intel-sweep` to **Topicovo** and moved it into the ovo family.
- Added feed profiles: `rsshub` (36氪快讯、虎嗅、机器之心、品玩、36氪资讯) and `wechat`/`local` for account-level RSS.
- Added local SQLite persistence: `runs`, `items`, `item_runs`; `history`, `trend`, `export` commands.
- Added `topicovo_history` and `topicovo_trend` MCP tools.
- Run directories now carry a short id to avoid same-second collisions.
- Kept the v0.1 behavior: six source adapters, normalization, dedup, ranking, Markdown brief, CLI/MCP/Skill.

## 0.1.0 — 2026-11-30

- Initial keyword-driven sweep: AIHOT, AI News Radar, Chinese/English RSS, arXiv, Hacker News.
- Unified `topicovo/1` item schema, URL canonicalization, title-similarity dedup, relevance/freshness ranking.
- Markdown brief + `items.jsonl` + `run.json`.
- CLI, MCP and Skill surfaces; zero third-party dependencies.

## 0.5.0 — 2026-11-30

- Host search is now the default discovery path: `search-plan` emits queries/purposes; the host agent uses its own WebSearch/WebFetch; `add-sources` ingests the found URLs and recomputes facts/coverage. A paid search API is only a headless fallback and is not required.
- Added stable evidence IDs: adding sources no longer renumbers existing `E01…` citations.
- HTML export via the local `report-html` generator: `export-draft --format html|both`; MCP `topicovo_export` supports `format`.
- Added MCP `topicovo_search_plan`, `topicovo_add_sources`; CLI `search-plan`, `add-sources`.
- Version/docs/tests updated.

## 0.6.0 — 2026-11-30

- Agent-native positioning: Skill/MCP are primary; CLI is debug/headless.
- `topicovo_next` / `next` control surface: returns stage, next tool, confirmation requirement, question cards/task card and next command; agents must not hardcode the workflow.
- Optional open-source adapters with fallback: trafilatura (article extraction), feedparser (RSS), RapidFuzz (English title dedup), jieba (Chinese query terms), markdown-it (HTML fallback).
- Optional extras: `extract`, `dedupe`, `zh`, `render`.
- research-to-publish handoff package: `export-r2p` writes draft/evidence/claims/platforms/manifest; `--run` creates r2p source/topic/claims/brief without writing editorial or publishing.
- Open-source reuse assessment document.
- 8 core tests including next-state machine and a mock model API path.
