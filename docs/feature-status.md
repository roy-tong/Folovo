# Feature status

Last updated: 2026-11-30 · Version: 0.9.0

States: **Available** means exercised end to end and covered by tests. **Preview** means it works but has less mileage or a known gap. **Not yet** means it is designed but not shipped.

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
| Topic candidates with human selection | Available | 3–5 evidence-grounded topics; host or fallback generation |
| Outline with human confirmation | Available | Sections carry key points, evidence IDs and word targets |
| Canonical draft plus platform variants | Preview | WeChat, Xiaohongshu, Zhihu, X, blog, newsletter, LinkedIn, video |
| Platform hard limits | Available | Length and paragraph limits fail review; Xiaohongshu variants are capped |
| Quality gate (citations, unsupported claims, numbers, diversity, platform) | Preview | Approval binds to the reviewed content hash; every platform variant gets its own fact check; numbers compare value and unit; 21 unit tests |
| Markdown and HTML export | Preview | HTML uses the local report-html generator when installed |
| research-to-publish handoff | Preview | Evidence bundle, claims, topic and brief; multi-source case passed |
| Static HTML deck from an approved draft | Preview | `deck.py` builds a five-page brief from the evidence ledger; My Voice renders it. Keeps evidence IDs and gaps; labels the result a structural draft; designed decks need My Voice Creative Direction; requires My Voice; no PPTX. |
| Host-mode generation (`prompt` / `apply`) | Available | No API key required; used in three real runs |
| OpenAI-compatible API mode | Preview | Optional; not required for the product |

## Surfaces

| Surface | State | Notes |
| --- | --- | --- |
| CLI | Available | Most mileage; `next` is the control surface |
| MCP (stdio, zero dependencies) | Preview | 27 tools; schema and gate parity checked |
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

- No external adoption or L2/L3 acceptance yet. Internal runs are not customer cases.
- The three real end-to-end topics were produced on v0.6.0. v0.7.0 and v0.7.1 verified the gate and quality fixes separately, not a new full content chain.
- Evidence items created before v0.7.0 have no `content_excerpt`; number checks fall back to the 300-character summary until the project is researched again.
- Newsletter fallback variants can fall below the 800-character minimum. This is a known pre-existing issue.
- Deck output is a static HTML adapter that requires My Voice; PPTX and report outputs are not shipped. v0.8.0 is a rename release and does not add formats; v0.9.0 adds the optional deck adapter.
- MCP and Skill surfaces have less mileage than the CLI.
- AIHOT and other sources keep their own terms; Folovo does not grant rights to third-party content.
