# Quickstart

Topicovo runs inside your own agent. The CLI is the shortest path to see the whole chain; Skill and MCP expose the same behavior.

## 1. Get the code

```bash
git clone https://github.com/roy-tong/Topicovo.git
cd Topicovo
python3 -m topicovo.cli --version
```

Optional install:

```bash
python3 -m pip install -e ".[extract,dedupe,zh]"
topicovo --version
```

Extras are optional. Without them, extraction falls back to the standard library, dedupe uses exact matching, and Chinese tokenization is skipped.

## 2. Create a project

```bash
topicovo start "人形机器人开始量产，2026 年是不是商业化拐点？" --project humanoid
```

Accepted seeds: a URL, a local file (`--file`), a product, a company, an event, a technology, a policy, a person, or free text. To skip the interview with defaults:

```bash
topicovo start "同一个输入" --project humanoid --defaults
```

## 3. Follow `next`

```bash
topicovo next humanoid --json
```

`next` returns one action: `stage`, `next_tool`, `next_command`, and whether user confirmation is required. Do not hardcode the order; call `next` after every user action.

## 4. Research with your agent's search

```bash
topicovo research humanoid --preview
topicovo search-plan humanoid
```

Take the queries to your agent's WebSearch/WebFetch. Collect 3–8 URLs, then:

```bash
topicovo add-sources humanoid --url "https://..." --url "https://..."
topicovo coverage humanoid
```

Mark official pages explicitly:

```bash
topicovo add-sources humanoid --kind official --url "https://company.example.com/press"
```

Company, product and event seeds need at least one official source before topics.

If the evidence is still thin, `next` stays at `research`. Either add more sources or accept the gaps with a reason:

```bash
topicovo accept-gap humanoid --note "Internal draft; missing official confirmation will be marked in the article"
```

## 5. Topics, outline, draft

```bash
topicovo topics humanoid --count 5
topicovo select-topic humanoid T1
topicovo outline humanoid --sections 5
topicovo confirm-outline humanoid O1
topicovo draft humanoid --platform wechat,xiaohongshu
topicovo review humanoid D1
topicovo approve humanoid D1
```

`review` checks citations, unsupported claims, numbers against the full source excerpt, source diversity and platform fit. A platform limit breach is a failed review.

Export:

```bash
topicovo export-draft humanoid D1 --platform wechat --format both
topicovo export-r2p humanoid D1 --platform wechat --out ./r2p-package
```

`export-draft --format html` uses the local report-html generator when it is available.

## 6. MCP

```json
{
  "mcpServers": {
    "topicovo": {
      "command": "python3",
      "args": ["-m", "topicovo.mcp"],
      "cwd": "/path/to/Topicovo"
    }
  }
}
```

Call `topicovo_next` after every user action and follow its `next_tool`. The server uses stdio JSON-RPC and has no runtime dependencies beyond the standard library.

## 7. Skill

Copy or symlink `skills/topicovo/` into your agent's skills directory. The skill reads `SKILL.md` and calls `scripts/topicovo`; it does not reimplement the workflow.

## Host-mode model calls

Topicovo can generate topics, outlines and drafts in two ways:

- **Host mode.** `topicovo prompt <project> topics` returns a system prompt, user payload and JSON schema. Your model answers; `topicovo apply <project> topics --file response.json` validates and stores it. No API key is needed.
- **API mode.** Set `TOPICOVO_MODEL_BASE_URL`, `TOPICOVO_MODEL_API_KEY` and `TOPICOVO_MODEL_NAME`; Topicovo calls an OpenAI-compatible endpoint.

Host mode is the default recommendation because the agent already has a model, search and user context.
