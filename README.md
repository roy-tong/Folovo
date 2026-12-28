# Folovo

<p><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

> [!IMPORTANT]
> **Consolidation Notice (2026-12):** Folovo's capabilities are now unified into OVO Lab's core product lines: marketing ad scripts and storefront landing-page workflows live inside **[Adovo (`roy-tong/Adovo`)](https://github.com/roy-tong/Adovo)**, while multi-source industry signal sweeps, evidence briefs, article polishing, and static HTML decks live inside **[Resovo (`roy-tong/Resovo`)](https://github.com/roy-tong/Resovo)** ([Product Page](https://roy-tong.github.io/ovo/resovo/en.html)). This repository remains available as an archive and compatibility reference.

**From signal to folio.**

Folovo is the evidence-backed content & creative deck engine inside **[OVO Lab](https://roy-tong.github.io/ovo/en.html)**. Bring an article, a product, a company, an event, or a half-formed thought. Your agent uses Folovo to find the evidence, propose topics, build an outline, and draft for the platform you actually publish on (or feed brand-aligned landing/creative briefs downstream to Adovo & Growovo). The same evidence ledger can become a Keynote-grade static HTML deck; the editions export also supports editable PowerPoint text.

It is not a generic writing tool or a prompt wrapper that writes faster. It keeps an evidence ledger, stops when the evidence is thin, and asks you to confirm the task and the final draft. Topic and outline confirmation follows the collaboration mode you choose.

[OVO Lab unified website](https://roy-tong.github.io/ovo/) · [Folovo product page](https://roy-tong.github.io/ovo/folovo/) · [Quickstart](docs/quickstart.md) · [Feature status](docs/feature-status.md)

**Follow the build:** [X @elliwoodtong](https://x.com/elliwoodtong) · [Join the OVO Lab Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Folovo/actions/workflows/tests.yml/badge.svg)](https://github.com/roy-tong/Folovo/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Status](https://img.shields.io/badge/status-early%20preview-orange)](docs/feature-status.md)

## Why we exist

Writing is no longer the bottleneck. Anyone can generate 2,000 words in a minute. What remains scarce is the part before the writing: knowing which topic is worth publishing, what the evidence actually says, where the sources disagree, and which claims cannot survive a fact check.

That is the **Content Production Gap**. Cheap text makes the gap wider, not smaller. A general agent can produce a draft from a prompt; it cannot tell you that your best sentence is unsupported, that two sources report different numbers, or that the platform you chose will punish the structure you wrote.

Folovo closes that gap by making evidence and human judgement part of the production line, not a cleanup step after it.

## What it does

1. **Start from anything.** A URL, a product, a company, an event, a person, a technology, a policy, or free text. Folovo asks at most three questions per turn and explains why each one matters.
2. **Build an evidence ledger.** It expands the seed through the sources you have configured, then hands the search plan to your agent's own WebSearch/WebFetch. Every claim keeps its source, quote and boundary.
3. **Propose topics, then an outline.** You get 3–5 evidence-grounded angles with the thesis, the gap and the risk. In `copilot` mode you pick one and confirm the outline; in `delegated` or `managed` mode the host may confirm both from the goal you stated.
4. **Draft for the platform.** WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn or video script. Each platform has its own length, structure and paragraph limits; a draft that breaks them fails review instead of shipping.
5. **Review before publish.** Citation integrity, unsupported claims, number checks against the full source excerpt, source diversity and platform fit. You approve the final draft.
6. **Turn the approved draft into a static HTML deck (optional).** Folovo builds a structured deck brief from the same evidence ledger and validates page density, typography, visual collisions, source traceability and narrative coverage before export. Creative decks require browser-measured layout evidence (`UNCHECKED` is never treated as `PASS`), and editable PowerPoint text is available through the editions export.

## Scenario entries

The public capability manifest and these docs use the same three scenario IDs. Folovo is in **early preview**, L2/L3 acceptance has **not passed**, and it is **not a delegated service**.

| Scenario | Entrypoints | Expected output and missing acceptance |
| --- | --- | --- |
| `direct-polish` | CLI `start --intent polish` → `confirm-task` → `prompt` / `apply` → `next`; MCP `folovo_start` → `folovo_draft`（`action=confirm_task`）→ `folovo_apply` → `folovo_next` | A polished draft, original-number checks and platform review without research, topics or an outline. Named final approval, independent blind review, direct-use adoption and L2/L3 are still missing. |
| `open-host-collaboration` | CLI `context` / `prompt` / `apply` / `next`; MCP `folovo_context`, `folovo_apply`, `folovo_next` | Revision-bound host artifacts, provenance, selective invalidation and the current next action. Independent cross-host real-task acceptance, named outcome acceptance and L2/L3 are still missing. |
| `creative-deck-delivery` | CLI `deck --tier creative`, then `--creative-file`; MCP `folovo_export` with `format=deck` and `creative` | `creative-plan.json`, a deck brief and host-attributed static `deck.html` marked `pending_visual_qa`. No PPTX. Independent visual QA, real blind review, adoption and L2/L3 are still missing. |

For an actual comparison, use `python3 -m ovo_eval` (the blind-review engine now lives in ovo-lab), then follow [the evaluation protocol](docs/evaluation.md). Preparation stays `not_run` / `pending_human_review`; the producing agent cannot supply independent review or adoption.

## Export multiple editions

Install `python3 -m pip install '.[editions]'` in the checkout. Run `folovo export-draft PROJECT D1 --format editions --targets wechat blog deck pptx` or use `folovo_export` with `format="editions"` and the same targets as an array. All four are selected by default. Each run creates a new local directory. An existing destination or an unapproved target stops the export.

WeChat gets an inline-styled HTML fragment and the blog gets a responsive page, each from its approved platform text. HTML slides and editable PowerPoint text boxes use the same page plan from the approved primary draft or the version selected with `--platform`. The shared HTML renderer can load My Taste design tokens from `FOLOVO_MYTASTE_HOME`. Slides show tables as text rows and images as descriptions or links. The manifest `editions.json` records block IDs, evidence, object placement and file hashes. Check each output visually and preview the fragment in the WeChat editor before publication. WeChat readers do not execute SMIL/JS in article bodies, so inline SVG motion stays static; use `folovo media gif --out click.gif` (optional `.[gif]` extra) for a looping click→reveal GIF, or link to an H5/mini-program for true interaction.

## How the gates work

Folovo is deliberately slow at the right moments.

- **Evidence gate.** Before topics, external evidence must reach 4 items and 3 independent sources; company, product and event seeds also need an official source. If the evidence is thin, `next` stops and shows the gaps. You can accept them explicitly with a reason, and they stay visible.
- **Human gates.** The task card and final draft always need explicit approval. Topic and outline confirmation depends on the mode: `copilot` asks you to choose the topic and confirm the outline; `delegated` and `managed` let the host confirm both from the stated goal. Direct polish confirms only the task and final draft instead of inventing intermediate candidates. Evidence sufficiency, platform limits, number checks and final approval do not change with the mode.
- **Platform hard limits.** Exceeding a platform's length or paragraph limit is a failed review, not a warning.

## Surfaces

Folovo ships one behavior on three surfaces. Use whichever your agent supports.

| Surface | Entry | Use it for |
| --- | --- | --- |
| Skill | [`skills/folovo/SKILL.md`](skills/folovo/SKILL.md) | Running the workflow inside Claude Code, Codex, Kimi Code or another agent that loads skills |
| MCP | `folovo-mcp` (stdio, zero dependencies) | Tool-calling agents that prefer MCP over shell |
| CLI | `folovo` | Debugging, headless runs and scripted checks |

The CLI, MCP server and Skill all call the same package. `next` is the control surface: after every user action, call it and follow `next_tool` / `next_command`.

## Collaboration modes

The mode changes who confirms the intermediate artifacts, never what must be true.

| Mode | Topic and outline | Final draft | Use it for |
| --- | --- | --- | --- |
| `copilot` (default) | You choose the topic and confirm the outline | You approve | New topics, sensitive claims or work where you want to steer |
| `delegated` | The host confirms both from the stated goal | You approve | Routine articles where only the final result needs your attention |
| `managed` | Same as `delegated` | You approve | Recurring content work; `watch run` reports which project is due |

```bash
folovo mode <project> delegated
folovo watch create <project> --interval-hours 24 --by <your-name>
folovo watch status
folovo watch run
```

`watch run` is an explicit host step that reports due projects and their next action. It does not generate content, install a daemon or run in the background. Evidence gates, platform limits, number checks and final approval are identical in all three modes.

## Quickstart

Requirements: Python 3.9+. The core runtime uses the standard library only.

```bash
git clone https://github.com/roy-tong/Folovo.git
cd Folovo

# 1. Create a project from anything
python3 -m folovo.cli start "人形机器人开始量产，2026 年是不是商业化拐点？" --project humanoid

# 2. Ask what to do next
python3 -m folovo.cli next humanoid --json
```

A typical flow:

```bash
python3 -m folovo.cli answer humanoid q_platform --value wechat
python3 -m folovo.cli task-card humanoid
python3 -m folovo.cli confirm-task humanoid

python3 -m folovo.cli research humanoid --preview
python3 -m folovo.cli search-plan humanoid
# Your agent searches with its own tools, then:
python3 -m folovo.cli add-sources humanoid --url "https://..." --url "https://..."

python3 -m folovo.cli topics humanoid --count 5
python3 -m folovo.cli select-topic humanoid T1
python3 -m folovo.cli outline humanoid
python3 -m folovo.cli confirm-outline humanoid O1

python3 -m folovo.cli draft humanoid --platform wechat
python3 -m folovo.cli review humanoid D1
python3 -m folovo.cli approve humanoid D1
python3 -m folovo.cli export-draft humanoid D1 --platform wechat --format both

# Optional: a static deck from the approved draft (requires My Taste)
python3 -m folovo.cli deck humanoid D1 --theme executive-editorial
```

From PyPI:

```bash
<!--OVO:folovo-preview-->pipx install folovo==1.6.7
folovo --version<!--/OVO:folovo-preview-->
```

Install the CLI and MCP server from source:

```bash
python3 -m pip install -e ".[extract,dedupe,zh]"
folovo --version
folovo-mcp
```

Pick an install profile instead of assembling dependencies by hand:

```bash
python3 -m pip install -e .                        # Core: content production
python3 -m pip install -e ".[professional]"        # Core + OVO Lab shared review
python3 -m pip install -e ".[creative]"            # Professional + HTML rendering
folovo profile --require professional              # exits non-zero if a piece is missing
```

`professional` adds `ovo-lab`, which owns the deterministic deck, language and evidence-boundary reviewers. `creative` uses the shared HTML renderer and local My Taste design assets. Set `FOLOVO_MYTASTE_HOME` or install My Taste. The profile command reports what is present, not that a deck passed review.

Optional extras add full-text extraction, fuzzy dedupe and Chinese tokenization. Without them, the core flow still runs.

## What a run looks like

From an internal end-to-end run on 2026-11-30 (not a customer case):

- Input: “人形机器人开始量产，2026 年是不是商业化拐点？”
- 7 evidence items, 13 extracted facts, 4 topic candidates.
- Selected angle: mass production is real; commercialization is still being validated.
- Review: `PASS_WITH_GAP`, with the missing official source and unsupported numbers listed.
- Output: a 2,453-character WeChat draft plus HTML, with the evidence appendix.

The same run exposed real defects — a missing evidence gate, sentence-length search queries, number checks against 300-character summaries. They are fixed in v0.7.0 and covered by tests. The [acceptance report](docs/02-真实任务验收-20261130.md) records what was verified and what was not.

## Local-first by design

- Content projects live in `~/.folovo/projects/<id>/`; SQLite history lives in `~/.folovo/`.
- No scheduler, no daemon, no background watcher. Every sweep, watch run and content step is a task you or your host starts; `watch run` only reports which project is due.
- No remote telemetry upload is enabled by default. Local capability and delivery events stay under `~/.folovo`; the shared `ovo_telemetry` adapter uploads only when the local consent policy allows it, and `DO_NOT_TRACK` / `OVO_TELEMETRY=off` still win. Account-level feed URLs and API keys stay in local config or environment variables.
- Empty results are valid. Folovo reports source gaps instead of filling them from memory.

## Status and boundaries

Folovo is an **early preview** and OVO Lab’s professional information and content operations direction, still in local incubation.

- v0.8.0 renames the product from Topicovo to Folovo. The internal real-task runs and the multi-source research-to-publish handoff were verified on v0.6–v0.7; the rename does not change behavior.
- v0.9.0 adds an optional deck output: an approved draft becomes a five-page deck brief plus a static HTML deck rendered by My Taste. It keeps evidence IDs and gaps, labels the output as a structural draft, and does not produce PPTX or a report yet. If My Taste is not installed, Folovo writes the brief and reports the missing renderer instead of faking a deck.
- v0.11.1 lets direct polish generate from the original text without an O1 outline and keeps section bodies in the newsletter fallback. Full article evidence and outline gates remain.
- v0.11.0 adds direct host delegation for sufficient existing material, CLI/MCP context and semantic submission, selective downstream invalidation, compiled shared policies, real shared parsing/acquisition, and free-form Creative Direction HTML. Polish checks numbers against the original without imposing research or article-length gates. Synthetic cross-host and visual fixtures pass; customer acceptance remains unclaimed.
- v0.10.0 adds intent routing (polish / opinion / hot-take / deep article / report / BP), task-scoped host context and host submissions, open host actions alongside `next_tool`, and a shared knowledge bridge with capability-usage records. Deck export prefers an approved platform variant and records renderer identity; Xiaohongshu uses the profile max of 900 characters instead of a hardcoded 700.
- Current outputs are articles, platform drafts, and the optional static HTML deck. The editions export includes editable PowerPoint text.
- The three real topics were produced on v0.6.0; v0.7.0–v0.7.1 added the evidence gate and quality fixes.
- **Renamed from Topicovo in v0.8.0.** Move an existing `~/.topicovo` to `~/.folovo`, and rename `TOPICOVO_*` environment variables to `FOLOVO_*`.
- The Skill and MCP surfaces are new; the CLI has the most mileage.
- AIHOT terms: personal research and internal use are free. External commercial products, client delivery, research reports, databases, plugins and RAG services require written authorization from AIHOT. Folovo keeps attribution and canonical links, and does not fetch full text behind paywalls.

If you need a delegated content service with an acceptance record, Folovo is not there yet. If you want an evidence-first production line inside your own agent, it is ready to try.

## Contributing

Issues and focused pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Security reports go through [SECURITY.md](SECURITY.md), not public issues.

## License

MIT. See [LICENSE](LICENSE).
