# Topicovo

<p><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

**From signal to story.**

Topicovo is agent-native content production. Bring an article, a product, a company, an event, or a half-formed thought. Your agent uses Topicovo to find the evidence, propose topics, build an outline, and draft for the platform you actually publish on.

It is not a prompt wrapper that writes faster. It keeps an evidence ledger, stops when the evidence is thin, and asks you to confirm the task, the topic, the outline and the final draft.

[OVO unified website](https://roy-tong.github.io/ovo/) · [Topicovo product page](https://roy-tong.github.io/ovo/topicovo/) · [Quickstart](docs/quickstart.md) · [Feature status](docs/feature-status.md)

**Follow the build:** [X @elliwoodtong](https://x.com/elliwoodtong) · [Join the OVO Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Topicovo/actions/workflows/tests.yml/badge.svg)](https://github.com/roy-tong/Topicovo/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Status](https://img.shields.io/badge/status-early%20preview-orange)](docs/feature-status.md)

## Why we exist

Writing is no longer the bottleneck. Anyone can generate 2,000 words in a minute. What remains scarce is the part before the writing: knowing which topic is worth publishing, what the evidence actually says, where the sources disagree, and which claims cannot survive a fact check.

That is the **Content Production Gap**. Cheap text makes the gap wider, not smaller. A general agent can produce a draft from a prompt; it cannot tell you that your best sentence is unsupported, that two sources report different numbers, or that the platform you chose will punish the structure you wrote.

Topicovo closes that gap by making evidence and human judgement part of the production line, not a cleanup step after it.

## What it does

1. **Start from anything.** A URL, a product, a company, an event, a person, a technology, a policy, or free text. Topicovo asks at most three questions per turn and explains why each one matters.
2. **Build an evidence ledger.** It expands the seed through the sources you have configured, then hands the search plan to your agent's own WebSearch/WebFetch. Every claim keeps its source, quote and boundary.
3. **Propose topics, then an outline.** You get 3–5 evidence-grounded angles with the thesis, the gap and the risk. You pick one. You confirm the outline.
4. **Draft for the platform.** WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn or video script. Each platform has its own length, structure and paragraph limits; a draft that breaks them fails review instead of shipping.
5. **Review before publish.** Citation integrity, unsupported claims, number checks against the full source excerpt, source diversity and platform fit. You approve the final draft.

## How the gates work

Topicovo is deliberately slow at the right moments.

- **Evidence gate.** Before topics, external evidence must reach 4 items and 3 independent sources; company, product and event seeds also need an official source. If the evidence is thin, `next` stops and shows the gaps. You can accept them explicitly with a reason, and they stay visible.
- **Four human gates.** Task card, topic, outline and final draft each require an explicit confirmation. The agent is instructed never to auto-advance.
- **Platform hard limits.** Exceeding a platform's length or paragraph limit is a failed review, not a warning.

## Surfaces

Topicovo ships one behavior on three surfaces. Use whichever your agent supports.

| Surface | Entry | Use it for |
| --- | --- | --- |
| Skill | [`skills/topicovo/SKILL.md`](skills/topicovo/SKILL.md) | Running the workflow inside Claude Code, Codex, Kimi Code or another agent that loads skills |
| MCP | `topicovo-mcp` (stdio, zero dependencies) | Tool-calling agents that prefer MCP over shell |
| CLI | `topicovo` | Debugging, headless runs and scripted checks |

The CLI, MCP server and Skill all call the same package. `next` is the control surface: after every user action, call it and follow `next_tool` / `next_command`.

## Quickstart

Requirements: Python 3.9+. The core runtime uses the standard library only.

```bash
git clone https://github.com/roy-tong/Topicovo.git
cd Topicovo

# 1. Create a project from anything
python3 -m topicovo.cli start "人形机器人开始量产，2026 年是不是商业化拐点？" --project humanoid

# 2. Ask what to do next
python3 -m topicovo.cli next humanoid --json
```

A typical flow:

```bash
python3 -m topicovo.cli answer humanoid q_platform --value wechat
python3 -m topicovo.cli task-card humanoid
python3 -m topicovo.cli confirm-task humanoid

python3 -m topicovo.cli research humanoid --preview
python3 -m topicovo.cli search-plan humanoid
# Your agent searches with its own tools, then:
python3 -m topicovo.cli add-sources humanoid --url "https://..." --url "https://..."

python3 -m topicovo.cli topics humanoid --count 5
python3 -m topicovo.cli select-topic humanoid T1
python3 -m topicovo.cli outline humanoid
python3 -m topicovo.cli confirm-outline humanoid O1

python3 -m topicovo.cli draft humanoid --platform wechat
python3 -m topicovo.cli review humanoid D1
python3 -m topicovo.cli approve humanoid D1
python3 -m topicovo.cli export-draft humanoid D1 --platform wechat --format both
```

Install the CLI and MCP server locally:

```bash
python3 -m pip install -e ".[extract,dedupe,zh]"
topicovo --version
topicovo-mcp
```

Optional extras add full-text extraction, fuzzy dedupe, Chinese tokenization and HTML rendering. Without them, the core flow still runs.

## What a run looks like

From an internal end-to-end run on 2026-11-30 (not a customer case):

- Input: “人形机器人开始量产，2026 年是不是商业化拐点？”
- 7 evidence items, 13 extracted facts, 4 topic candidates.
- Selected angle: mass production is real; commercialization is still being validated.
- Review: `PASS_WITH_GAP`, with the missing official source and unsupported numbers listed.
- Output: a 2,453-character WeChat draft plus HTML, with the evidence appendix.

The same run exposed real defects — a missing evidence gate, sentence-length search queries, number checks against 300-character summaries. They are fixed in v0.7.0 and covered by tests. The [acceptance report](docs/02-真实任务验收-20261130.md) records what was verified and what was not.

## Local-first by design

- Content projects live in `~/.topicovo/projects/<id>/`; SQLite history lives in `~/.topicovo/`.
- No scheduler, no daemon, no background watcher. Every run is a task you start.
- No telemetry. Account-level feed URLs and API keys stay in local config or environment variables.
- Empty results are valid. Topicovo reports source gaps instead of filling them from memory.

## Status and boundaries

Topicovo is an **early preview** and the fourth product in the OVO family, still in local incubation.

- v0.7.0 has passed internal real-task runs and a multi-source research-to-publish handoff, but it has **not** passed the OVO L2/L3 acceptance that would let us call it a delegated service.
- The three real topics were produced on v0.6.0; v0.7.0 adds the evidence gate and quality fixes and has been verified separately.
- The Skill and MCP surfaces are new; the CLI has the most mileage.
- AIHOT terms: personal research and internal use are free. External commercial products, client delivery, research reports, databases, plugins and RAG services require written authorization from AIHOT. Topicovo keeps attribution and canonical links, and does not fetch full text behind paywalls.

If you need a delegated content service with an acceptance record, Topicovo is not there yet. If you want an evidence-first production line inside your own agent, it is ready to try.

## Contributing

Issues and focused pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Security reports go through [SECURITY.md](SECURITY.md), not public issues.

## License

MIT. See [LICENSE](LICENSE).
