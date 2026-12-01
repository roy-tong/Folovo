# Feature status

Last updated: 2026-12-01 · Version: 0.11.1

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
| Creative deck tier with real creative planning | Preview | `creative.py` turns the deck brief into `folovo.creative-plan/1`: business goal, audience, fact pack, gaps and the scene plan are filled from the ledger, while concept, motif, art direction and visual references stay `pending_author` — the machine does not write them. Visual QA items are read from My Voice's `qa-scorecard.md` and stay `unchecked`. Host submissions are checked against the same plan (3–5 references per the module contract); the plan, its digest and open fields are stored with the export. Falls back to the professional tier with the reason recorded when the module is unavailable; a synthetic free-form HTML deck has been generated and browser-checked; no real customer creative deck or human signoff has been accepted. |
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

- Four released-product L2 sessions are complete; direct-polish rerun on 0.11.1 reaches `review_passed` and stops at `approve`. No human approval, direct-use adoption, L3 or L4 evidence exists yet.
- The three real end-to-end topics were produced on v0.6.0. v0.7.0 and v0.7.1 verified the gate and quality fixes separately, not a new full content chain.
- Evidence items created before v0.7.0 have no `content_excerpt`; number checks fall back to the 300-character summary until the project is researched again.
- Direct polish no longer requires external independent sources or an outline. Full articles keep the evidence and outline gates; newsletter fallback preserves the full draft and platform length limits still apply.
- Deck output is a static HTML adapter that requires My Voice; PPTX and report outputs are not shipped. v0.8.0 is a rename release and does not add formats; v0.9.0 adds the optional deck adapter.
- MCP and Skill surfaces have less mileage than the CLI.
- AIHOT and other sources keep their own terms; Folovo does not grant rights to third-party content.
