# Quickstart

> Renamed from Topicovo in v0.8.0. Move `~/.topicovo` to `~/.folovo` and rename `TOPICOVO_*` environment variables to `FOLOVO_*`.

Folovo runs inside your own agent. The CLI is the shortest path to see the whole chain; Skill and MCP expose the same behavior.

## 1. Get the code

```bash
git clone https://github.com/roy-tong/Folovo.git
cd Folovo
python3 -m folovo.cli --version
```

Optional install:

```bash
python3 -m pip install -e ".[extract,dedupe,zh]"
folovo --version
```

Extras are optional. Without them, extraction falls back to the standard library, dedupe uses exact matching, and Chinese tokenization is skipped.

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

# Optional static deck; requires My Voice
folovo deck humanoid D1 --theme executive-editorial
```

`export-draft --format html` uses the local report-html generator when it is available. `deck` writes `deck-brief.json` and `deck.md` even when My Voice is missing; `deck.html` is produced only when `registry/render_deck.py` is found. No PPTX.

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

- **Host mode.** `folovo prompt <project> topics` returns a system prompt, user payload and JSON schema. Your model answers; `folovo apply <project> topics --file response.json` validates and stores it. No API key is needed.
- **API mode.** Set `FOLOVO_MODEL_BASE_URL`, `FOLOVO_MODEL_API_KEY` and `FOLOVO_MODEL_NAME`; Folovo calls an OpenAI-compatible endpoint.

Host mode is the default recommendation because the agent already has a model, search and user context.
