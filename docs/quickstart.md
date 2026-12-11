# Quickstart

> Renamed from Topicovo in v0.8.0. Move `~/.topicovo` to `~/.folovo` and rename `TOPICOVO_*` environment variables to `FOLOVO_*`.

Folovo runs inside your own agent. The CLI is the shortest path to see the whole chain; Skill and MCP expose the same behavior. Folovo is in **early preview**, L2/L3 acceptance has **not passed**, and it is **not a delegated service**.

## Choose a scenario

- `direct-polish`: start with an existing article using `folovo start <article> --project polish --intent polish`, then run `confirm-task`, `prompt` / `apply` and `next`. MCP equivalents are `folovo_start` → `folovo_draft` (`action=confirm_task`) → `folovo_apply` → `folovo_next`. The expected output is a reviewed polished draft with original-number checks; named approval, independent blind review, direct-use adoption and L2/L3 remain open.
- `open-host-collaboration`: use `context`, `prompt`, `apply` and `next`, or MCP `folovo_context`, `folovo_apply` and `folovo_next`. Echo the issued revision and writing bindings. Expected outputs are revision-bound host artifacts, provenance and the current next action; independent cross-host acceptance, named outcome acceptance and L2/L3 remain open.
- `creative-deck-delivery`: after draft approval, run `folovo deck <project> D1 --tier creative`, complete the pending author fields, then submit `--creative-file creative.json`; MCP uses `folovo_export` (`format=deck`). Expect `creative-plan.json`, a brief and static `deck.html` marked `pending_visual_qa`. There is no PPTX; independent visual QA, real blind review, adoption and L2/L3 remain open.

For content or visual comparison, the actual entry is `python3 -m ovo_eval` (CLI only); see [evaluation](evaluation.md). A prepared run is `not_run` / `pending_human_review`, not a passed blind review.

## 1. Get the code

```bash
git clone https://github.com/roy-tong/Folovo.git
cd Folovo
python3 -m folovo.cli --version
```

Install profile:

```bash
python3 -m pip install -e .                     # Core
python3 -m pip install -e ".[professional]"     # Core + OVO Lab shared review
folovo profile --require professional           # exits non-zero when a piece is missing
```

`professional` adds `ovo-lab` for the deck, language and evidence-boundary reviewers. A creative deck also needs the shared HTML renderer and the local My Taste asset pack. Extras remain optional. Without them, extraction falls back to the standard library, dedupe uses exact matching, and Chinese tokenization is skipped.

## Collaboration modes

The default is `copilot`. Switch a project when you want the host to confirm the topic and outline from the goal you stated:

```bash
python3 -m folovo.cli mode <project> delegated
python3 -m folovo.cli watch create <project> --interval-hours 24 --by <your-name>
python3 -m folovo.cli watch status
python3 -m folovo.cli watch run
```

`watch run` is an explicit check for due projects; it does not generate content or run a daemon. Final approval, evidence sufficiency, platform limits and number checks are unchanged.

## 2. Create a project

```bash
folovo start "人形机器人开始量产，2026 年是不是商业化拐点？" --project humanoid
```

Accepted seeds: a URL, a local file (`--file`), a product, a company, an event, a technology, a policy, a person, or free text. To skip the interview with defaults:

```bash
folovo start "同一个输入" --project humanoid --defaults
```

## 3. Follow `next`

```bash
folovo next humanoid --json
```

`next` returns one action: `stage`, `next_tool`, `next_command`, and whether user confirmation is required. Do not hardcode the order; call `next` after every user action.

## 4. Research with your agent's search

```bash
folovo research humanoid --preview
folovo search-plan humanoid
```

Take the queries to your agent's WebSearch/WebFetch. Collect 3–8 URLs, then:

```bash
folovo add-sources humanoid --url "https://..." --url "https://..."
folovo coverage humanoid
```

Mark official pages explicitly:

```bash
folovo add-sources humanoid --kind official --url "https://company.example.com/press"
```

Company, product and event seeds need at least one official source before topics.

If the evidence is still thin, `next` stays at `research`. Either add more sources or accept the gaps with a reason:

```bash
folovo accept-gap humanoid --note "Internal draft; missing official confirmation will be marked in the article"
```

## 5. Topics, outline, draft

```bash
folovo topics humanoid --count 5
folovo select-topic humanoid T1
folovo outline humanoid --sections 5
folovo confirm-outline humanoid O1
folovo draft humanoid --platform wechat,xiaohongshu
folovo review humanoid D1
folovo approve humanoid D1
```

`review` checks citations, unsupported claims, numbers against the full source excerpt, source diversity and platform fit. A platform limit breach is a failed review.

Export:

```bash
folovo export-draft humanoid D1 --platform wechat --format both
folovo export-r2p humanoid D1 --platform wechat --out ./r2p-package

# Optional static deck; requires My Taste
folovo deck humanoid D1 --theme executive-editorial
```

`export-draft --format html` uses the local report-html generator when it is available. `deck` writes `deck-brief.json` and `deck.md` even when My Taste is missing. It executes only the `document_renderer` executable declared in My Taste `manifest.json`; `deck.html` is successful only when that run creates non-empty HTML and a matching `render-manifest.json` at previously absent per-invocation staging paths. The executable is re-resolved/re-hashed after execution, and the validated pair is published under an exclusive lock; metadata-only touches cannot become success. The export records full manifest/module/entry/executable identities. Host-authored creative HTML remains attributed to `renderer: host`. No PPTX.

## 6. MCP

```json
{
  "mcpServers": {
    "folovo": {
      "command": "python3",
      "args": ["-m", "folovo.mcp"],
      "cwd": "/path/to/Folovo"
    }
  }
}
```

Call `folovo_next` after every user action and follow its `next_tool`. The server uses stdio JSON-RPC and has no runtime dependencies beyond the standard library.

## 7. Skill

Copy or symlink `skills/folovo/` into your agent's skills directory. The skill reads `SKILL.md` and calls `scripts/folovo`; it does not reimplement the workflow.

## Host-mode model calls

Folovo can generate topics, outlines and drafts in two ways:

- **Host mode.** `folovo prompt <project> topics` returns a system prompt, user payload and JSON schema. Your model answers; `folovo apply <project> topics --file response.json` validates and stores it. For `draft` and `platform_adapt`, echo the pack's `prompt_sha256` and `writing_engine` in the response; apply verifies the issued binding and never reloads the module at submission. Direct responses without it remain unattributed. No API key is needed.
- **API mode.** Set `FOLOVO_MODEL_BASE_URL`, `FOLOVO_MODEL_API_KEY` and `FOLOVO_MODEL_NAME`; Folovo calls an OpenAI-compatible endpoint.

Host mode is the default recommendation because the agent already has a model, search and user context.

## Adaptive strategy decisions

Use `recommended_actions` to perform the host work when `next_tool` is empty and the strategy is plan. Re-open `next` after the work. `workflow_gate` identifies the existing user decision or product gate. Newly received material, draft edits and review results can change the choice.

Request choices using an empty planning object. Pass the same window, slots, conflicts and observations when submitting the proposal. Windows use timezone-aware `start` and `end`. `slots` maps choice IDs to narrower windows. `observations.for_decision` links feedback to a saved combination. Compare alternatives and return `proposal` with the request’s `basis`, `producer_id`, `decision` (plan, wait, stop), `reason`, `alternative`, `revisit_when` and `phases`. A phase supplies `scope`, `start_when`, `choices`, `rationale`, `observe`, `stop_if`. Only the first starts `now`. Wait/stop use an empty phase list. A wait may include `wake_at`; check again sooner if facts change.
