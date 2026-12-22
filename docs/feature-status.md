# Feature status

Last updated: 2026-12-22 · Version: 1.6.1

States: **Available** means exercised end to end and covered by tests. **Preview** means it works but has less mileage or a known gap. **Not yet** means it is designed but not shipped.

Folovo remains in **early preview**. L2/L3 acceptance has not passed and it is not a delegated service. The scenario declarations below are discovery and verification references, not adoption claims.

## Keynote Motion Presentation & Presentation Strategy (1.6.0–1.6.1, 2026-12-22)

- **Stage Keynote automated motion (`ovo_content.interactive_widgets`, `deck_routes.py`, `art_director.py`, `docs/03-表达与演示产品策略-v1-20261222.md`)**: Codifies three explicit delivery modes (`stage_keynote`, `executive_read`, `qa_sandbox`). Stage presentations default to `layout="keynote_motion"` (34/66 minimal narrative + full visual canvas) with zero-fiddle automated motion (`frame_scrubber` 60fps Canvas spherical 360° auto-pan & smooth sequence glide, `before_after_slider` auto-sweep wipe, `scenario_morph` rolling-number showcase), single-file offline HTML (`connect-src 'none'`), and auto-dimming chapter navigation (`←/→`, `F`, `N`).
- **Anti-simulation-lab quality guardrails (`folovo/visual_eval.py`)**: Automatically flags `simulation_lab_on_stage` (3+ manual sliders outside `qa_sandbox`), `interactive_stage_crowding` (cards crowding a motion canvas), and `manual_controls_on_stage` (`autoplay=False`/`minimal=False` in `stage_keynote`).
- **Real-file SHA-256 media binding (`--media-binding` / `ovo.media-binding/1`)**: Validates local media bytes on disk before deck export, blocking missing files, hash tampering, path traversal (`../`), absolute paths, symlink escapes, and slide/shot mismatches.

## Risk-tiered delivery, Studio Deck + PPTX, Preference Learning & Visual Eval (1.5.0, 2026-12-15)

- **Risk-tiered low-friction delivery (`FOL-01`, `folovo/risk_delivery.py`, `folovo.risk-delivery/1`)**: Integrates `ovo_acceptance.risk_policy` (`low` / `standard` / `elevated` / `high`) and `ovo_acceptance.business_view` (`ovo.business-view/1`, fail-soft standalone). Low-risk tasks (`private_polish`, `internal_ppt`, `material_organize`, `personal_notes`) deliver editable outputs immediately with non-blocking audit logs; standard tasks surface fact/language/boundary warnings without blocking unless hard `FAIL`; elevated/high tasks enforce evidence sufficiency and HMAC human approval (`folovo/review.py` + `folovo/approval.py`). `folovo/modes.py` supports `gate_policy(mode, risk_tier=...)`, and `folovo/watch.py` guards `watches.json` with cross-platform `FileLock` and atomic replacement.
- **3-stage Art Director & Studio Deck + editable tonal-band PPTX (`folovo/deck_studio.py`, `folovo/design.py`, `folovo/renderers/studio_pptx.py`)**: Compiles `ovo.deck-studio/1` through Content → Style Archetype → Single Unified Palette (tonal band system) → Per-Page Design Routes into 16:9 HTML, vector PDF, per-slide PNG, and native editable 16:9 PowerPoint (`.pptx`) shapes + embedded visuals.
- **My Voice / My Taste incremental preference learning (`FOL-02`, `folovo/preference_learning.py`, `folovo.preference-learning/1`)**: Local, user-owned, portable preference store under `<workspace>/.folovo/preferences/` with `feedback-events.jsonl`, `my-voice-learned.json`, `my-taste-learned.json`, deterministic structural edit diffs, rollback support, and strict isolation between `personal_preference`, `objective_fact`, and `domain_rule`. Exposed via `folovo_editorial_memory` MCP actions and `python3 -m folovo.preference_learning`.
- **Visual creation real evaluation (`FOL-03`, `folovo/visual_eval.py`, `folovo.visual-eval/1`)**: Evaluates 3-stage Art Director coherence, real `.pptx` OOXML editability/font-floor/overflow/title parity via stdlib `zipfile` + XML, and HTML deck review (`deck_workbench.audit_deck_file`), aggregating verdicts via `ovo_acceptance.verdicts.aggregate()`.
- **Cross-product handoffs on MCP**: `folovo_context` (`action=import_askovo_reasoning`) exposes `contracts.import_askovo_reasoning` + `ovo.handoff-receipt/1`; `folovo_export` (`format=direct_deliver` / `storyboard_handoff`) exposes risk-tiered delivery and HMAC-verified `ovo.storyboard-handoff/1` while keeping the MCP catalog fixed at **12 high-level tools**.
- **Verification:** Offline unit suite passes across all modules including `test_risk_delivery.py`, `test_preference_learning.py`, `test_visual_eval.py`, `test_deck_studio.py`, `test_modes.py`, `test_review_gates.py`, and `test_watch.py`. Independent human visual QA, real named-human L2/L3 acceptance, and customer adoption remain open.

## WeChat compatibility layer and GIF fallback (0.23.0, 2026-12-12)

- `folovo/wechat_compat.py` is the single home for the editor transforms (list markers, quote→section, table/pre width exemptions, code resets, local image decoding, SVG wrapper, multi-image grid) and exposes `WECHAT_COMPAT_PROFILE`; `renderers/wechat.py` is a thin theme-aware projection.
- Shared `ovo_content.frontend_compat.audit_wechat_html` reports `wechat_list_marker_missing`, `wechat_table_ignore_width_missing`, `wechat_code_ignore_width_missing`, `wechat_blockquote_double_bar` and `wechat_smil_paused`, so the same constraints the renderer fixes are auditable.
- `folovo media gif` builds the looping click→reveal GIF fallback (`folovo/media.py`, optional `folovo[gif]` with Pillow) for clients that do not execute SMIL.
- **Verification:** `tests/test_wechat_svg_mermaid_grid.py` (8), `tests/test_media_gif.py` (2, skipped without Pillow) and shared `tests/test_visual_and_compat.py` (6) pass. Real-editor paste/QR checks remain manual.

## SVG interaction, Mermaid and multi-image grid (0.22.0, 2026-12-11)

- ` ```svg ` fenced blocks keep inline SVG and SMIL motion (`animate`, `animateTransform`), strip scripts / event handlers / `javascript:` URLs, and are wrapped in a `data-ignore-width` scroll section with `max-width:100%`.
- ` ```mermaid ` fenced blocks render through `FOLOVO_MERMAID_RENDERER` (stdin source → stdout SVG). A missing or failing renderer is an explicit error; the product never invents a diagram.
- Consecutive standalone images render as a 2–3 column WeChat grid with `data-ignore-width`; a single image stays a `<figure>`.
- **Reader limitation (2026-12-12):** the tested WeChat reader does not execute SMIL click/autoplay, so a tap-to-reveal inline SVG stays static. Keep `svg` blocks for static diagrams; use GIF/WebP for motion, or link to an H5/mini-program for true interaction.

## Named approval and editorial handoff (0.18.0, 2026-12-09)

- Final approval for elevated/high-risk and standard workflow drafts requires a named human actor, an interactive TTY and the displayed confirmation phrase (`APPROVE <draft> <content-fingerprint>`). The CLI issues a signed, short-lived HMAC confirmation bound to the project, draft, review and content hash; the Python API refuses a bare actor string. MCP `folovo_review` (`action=approve`) never records approval; it returns the command for the user to run.
- Exported content artifacts and `ovo.storyboard-handoff/1` carry the same verified `approval` binding. Growovo and Vidovo verify the digest and approval before accepting handoff.

## Scenario declarations

| Scenario ID | State | Entrypoints and expected output | Test / evidence / status references | Missing acceptance |
| --- | --- | --- | --- | --- |
| `direct-polish` | Preview | CLI `start --intent polish` → `confirm-task` → `prompt` / `apply` → `next`, or low-risk `python3 -m folovo.risk_delivery deliver`; MCP `folovo_start` / `folovo_draft` / `folovo_apply` / `folovo_next`. Reviewed polished draft with original-number checks, without research/topics/outline. | `test_host_open_workflow.py`, `test_review_gates.py`, `test_risk_delivery.py` | Named human final approval (for public/elevated), independent blind review, direct-use adoption, L2/L3 |
| `open-host-collaboration` | Preview | CLI `context` / `prompt` / `apply` / `next`; MCP `folovo_context` / `folovo_apply` / `folovo_next` (there is no MCP prompt tool). Revision-bound artifacts, provenance, selective invalidation, Askovo seven-node reasoning import and next action. | `test_host_open_workflow.py`, `test_knowledge_bridge.py`, `test_contracts.py`; evidence: `docs/02-真实任务验收-20261130.md` | Independent cross-host real-task acceptance, named outcome acceptance, L2/L3 |
| `creative-deck-delivery` | Preview | CLI `deck --tier creative` / `--creative-file` and `deck --studio --pptx`; MCP `folovo_export` (`format=deck` / `studio`). Outputs `creative-plan.json`, `deck.html` (`pending_visual_qa` until visual signoff), editable 16:9 PPTX (via Studio/editions), and `folovo.visual-eval/1` editability audit. | `test_deck_tiers.py`, `test_deck_creative_plan.py`, `test_deck_studio.py`, `test_visual_eval.py` | Independent human visual QA, real blind review, direct/edited adoption, L2/L3 |

The actual blind evaluation entry is `python3 -m ovo_eval` (CLI only; Folovo keeps one deprecation hint), with submit/reveal/report/adopt documented in `docs/evaluation.md`. It starts at `not_run` / `pending_human_review`; no real blind review or adoption has been supplied.

## Content workflow

| Capability | State | Evidence / notes |
| --- | --- | --- |
| Open input (article, product, company, event, person, technology, policy, free text) | Available | `ingest.detect_seed_type`; unit tests and three real runs |
| Guided intake, at most 3 questions per turn | Available | Question cards carry `why`, options, default, skip and examples |
| Risk-tiered low-friction delivery (`FOL-01`) | Preview | `folovo/risk_delivery.py` (`low`/`standard`/`elevated`/`high`), `ovo.business-view/1` projection, non-blocking audit logs for low risk, HMAC + evidence gate enforced for elevated/high; `tests/test_risk_delivery.py` |
| Task card with human confirmation | Available | `agent.next_step` sets `requires_user_confirmation`; research is rejected before confirmation in standard/elevated workflows |
| Evidence ledger with IDs, facts, entities and coverage | Available | `items.jsonl`, `facts.jsonl`, `entities.json`, `coverage.json` |
| Evidence gate before topics | Available | External evidence ≥ 4, independent sources ≥ 3 (reprints merge into one), official source for company/product/event |
| Explicit gap acceptance | Available | `accept-gap --note`; gaps remain visible and the acceptance expires when the gap list or evidence snapshot changes |
| Host-first search plan | Available | Short entity + intent queries; the agent uses its own WebSearch/WebFetch |
| Collaboration modes (`copilot` / `delegated` / `managed`) + risk-tier policy | Preview | `folovo mode <project> <mode>` and `modes.gate_policy(mode, risk_tier=...)`; `tests/test_modes.py`, `tests/test_risk_delivery.py` |
| Due-project watch (`watch create/status/run/pause/resume`) | Preview | Explicit host step with cross-platform `FileLock` + atomic `watches.json` writes; never generates content or installs a daemon; `tests/test_watch.py` |
| Canonical draft plus platform variants | Preview | WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn, video |
| Quality gate (citations, unsupported claims, numbers, diversity, platform, language) | Preview | Approval binds to the reviewed content hash; every platform variant gets its own fact check; business-language audit blocks internal artefact names and warns on AI filler; organisation tables use `ovo.table-review/1` |
| Studio Deck + 3-stage Art Director + editable tonal-band PPTX | Preview | `folovo deck --studio --pptx` / MCP `folovo_export` (`format=studio`); 3-stage Art Director (Content → Style → Unified Palette → Page Routes), 36+ palettes, 13 layouts, 30+ icons, SVG visuals, HTML/PDF/PNG and native editable 16:9 `.pptx`; `tests/test_deck_studio.py` |
| Visual creation real evaluation (`FOL-03`) | Preview | `folovo/visual_eval.py` (`folovo.visual-eval/1`): Art Director coherence + real `.pptx` OOXML editability/font-floor/overflow/title parity + HTML deck review aggregated via `verdicts.aggregate()`; `tests/test_visual_eval.py` |
| My Voice / My Taste incremental preference learning (`FOL-02`) | Preview | `folovo/preference_learning.py` (`folovo.preference-learning/1`): local `.folovo/preferences/` store, structural edit diffs, portable `my-voice-learned.json` / `my-taste-learned.json`, event rollback, strict category isolation, split manifest diagnostics; `tests/test_preference_learning.py` |
| Multi-format editions | Preview | `export-draft --format editions` shares approved blocks, citations and page layout across WeChat, blog, HTML slides and editable PPTX text. |
| Professional delivery loop (`delivery`) | Preview | `content_coverage`, `coverage-gold`, `narrative_spine`, `design_request` / `design_check`, Ready/Accepted and false-Ready ledger. No real Accepted run yet. |
| Cross-product contracts (C-01, Proof Bundle, Askovo import, Vidovo storyboard handoff) | Preview | `folovo/contracts.py` + MCP `folovo_context` / `folovo_export` + `ovo.handoff-receipt/1` integration; `tests/test_contracts.py`, `tests/test_risk_delivery.py` |
| Blind content/visual evaluation | Preview | `ovo_eval.blind_review` (`ovo-lab`); `Folovo/folovo/evaluation.py` is a compatibility facade; fixture tests pass, no real blind review or adoption run supplied yet. |
| Host-mode generation (`prompt` / `apply`) | Available | No API key required; used in three real runs |

## Surfaces

| Surface | State | Notes |
| --- | --- | --- |
| CLI | Available | Most mileage; `next` is the control surface; standalone module CLIs (`risk_delivery`, `preference_learning`, `visual_eval`) |
| MCP (stdio, zero dependencies) | Preview | **12 high-level tools** (`start`, `next`, `research`, `draft`, `review`, `export`, `status`, `project`, `context`, `apply`, `platforms`, `editorial_memory`) with schema, risk-tiered delivery, Studio Deck, preference learning and handoff parity |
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

- Four released-product sessions reached their L2 review points but did not pass L2 acceptance; no real named-human approval run, direct-use adoption, passed L2/L3 acceptance or L4 evidence exists yet.
- Editable 16:9 PPTX export works via Studio Deck (`studio_pptx.py`) and editions (`pptx.py`, requiring `python-pptx` / `.venv`), while the legacy My Taste creative HTML adapter remains HTML-first and independent human visual QA remains pending.
- Mechanical visual & PPTX evaluation (`folovo.visual-eval/1`) verifies Art Director coherence, native OOXML text editability, font floor and title parity, but does not replace human aesthetic review.
- MCP and Skill surfaces have less mileage than the CLI.
- AIHOT and other sources keep their own terms; Folovo does not grant rights to third-party content.
