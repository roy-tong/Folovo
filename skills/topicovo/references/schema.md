# Topicovo 归一化字段

每条记录是一个 `topicovo/1` item。所有源都映射到同一组字段，源特有的信息放在 `native`。

## 顶层字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema_version` | string | 固定 `topicovo/1` |
| `id` | string | 16 位稳定哈希，源 id + canonical URL + 标题 |
| `source` | object | 来源元信息，见下 |
| `title` | string | 清洗后的标题（中文优先） |
| `title_original` | string/null | 原文标题，便于对照 |
| `summary` | string | 清洗后的摘要，最多约 900 字 |
| `content_excerpt` | string | 正文摘录，最多约 1500 字；质量门校验数字/引文时优先使用，缺失时退回 `summary` |
| `url` | string | 原文链接，canonical 化 |
| `url_page` | string/null | 源站阅读页（如 AIHOT item 页） |
| `author` | string/null | 作者或账号 |
| `published_at` | string | UTC ISO8601；缺失时用抓取时间并标记 |
| `fetched_at` | string | 抓取时间，UTC ISO8601 |
| `lang` | string | `zh` / `en` / `other` |
| `category` | string | `model` / `product` / `industry` / `paper` / `tutorial` / `opinion` / `funding` / `policy` / `tool` / `other` |
| `tags` | array | 源站标签或栏目 |
| `native` | object | 源站原始信号，见下 |
| `query` | object | 本次检索的命中信息 |
| `rank_score` | number | 本次检索的相对排序分，0–110 左右 |
| `cluster_id` | string | 去重后的簇 id，等于主条目 id |
| `duplicate_of` | string/null | 保留字段；当前去重直接合并，不单列重复项 |
| `also_seen_in` | array | 同一事件的其他来源 id |
| `duplicate_count` | number | 合并了多少条 |

## `source`

| 字段 | 说明 |
| --- | --- |
| `id` | `aihot` / `reports` / `radar` / `rss:<feed>` / `arxiv` / `hn` |
| `name` | 展示名 |
| `kind` | `curated_api` / `report_archive` / `archive_json` / `rss` / `paper_api` / `forum_api` |
| `lang` | 源的主要语言 |
| `weight` | 源权重，参与排序：AIHOT/日报 1.15，radar 1.10，arXiv 1.05，RSS 1.0，HN 0.90 |

## `native`

不同源的原始信号，不强行统一口径：

| 源 | 字段 |
| --- | --- |
| `aihot` | `score`（0–100）、`score_kind=aihot_score`、`reason`、`selected`、`native_category`、`discovered_at` |
| `aihot` 热点 | `story_id`、`source_count`、`signal_count`、`participant_count`、`story_digest`、`report_count` |
| `reports` | `score_kind=aihot_report`、`report_date`、`section`（头条/快讯/亮点/栏目） |
| `radar` | `score`（0–1）、`score_kind=radar_ai_score`、`ai_label`、`source_tier`、`site_id`、`site_name`、`story_id` |
| `rss` | `score_kind=rss` |
| `arxiv` | `score_kind=arxiv` |
| `hn` | `score`（points）、`score_kind=hn_points`、`hn_id`、`comments` |

## `query`

| 字段 | 说明 |
| --- | --- |
| `terms` | 本次检索词列表 |
| `matched_terms` | 该条命中的词 |
| `relevance` | 0–1，标题命中权重高于摘要 |
| `freshness` | 0–1，按半衰期衰减 |
| `rank_score` | 综合排序分 |

排序公式：

```
rank_score = 100 × (0.55 × relevance + 0.30 × freshness + 0.15 × source_weight)
           + native_bonus
```

`native_bonus` 按源站评分口径归一：AIHOT 0–100 分除以 10，radar 0–1 分乘 5，HN points 取对数；AIHOT 精选再加 6，未精选减 4。这个分数只用于本次检索排序，不是可信度。

## 归一化规则

- **时间**：ISO8601、RFC 2822、常见中文日期、epoch 都尝试解析；统一 UTC；缺失时用抓取时间并标记 `published_at_estimated=true`。
- **URL**：小写 scheme/host，去掉 `www.`，去掉 utm/spm/from/ref 等跟踪参数，去 fragment，去尾斜杠。
- **文本**：去 HTML 标签、script/style、零宽字符，合并空白，HTML 实体反转义。
- **语言**：中文字符占比 ≥15% 判为 `zh`；拉丁字母占比 ≥50% 判为 `en`；否则 `other`。
- **分类**：先看源站分类/标签映射，再看关键词规则；映射表见 `topicovo/normalize.py`。
- **去重**：先按 canonical URL 精确合并；再按标题相似度合并（中文按字符二元组 Jaccard，英文按词集合 Jaccard，阈值 0.82）。合并时保留质量更高的一条，其他来源写入 `also_seen_in`。

## 示例

```json
{
  "schema_version": "topicovo/1",
  "id": "82c131330fdd4c01",
  "source": {
    "id": "aihot",
    "name": "AIHOT",
    "kind": "curated_api",
    "lang": "zh",
    "weight": 1.15
  },
  "title": "百度智能云在香港发起具身智能产业联盟，已服务35家具身企业",
  "title_original": null,
  "summary": "百度智能云作为发起单位之一参与筹建香港前沿科技产业发展联盟……",
  "url": "https://mp.weixin.qq.com/s/lw6AJ01VfztYmSMEMhuqIQ",
  "url_page": "https://aihot.news/items/sv17jjkk2rlkkco3ayjhyupzl",
  "author": null,
  "published_at": "2026-11-25T14:56:00Z",
  "published_at_estimated": false,
  "fetched_at": "2026-11-30T08:19:55Z",
  "lang": "zh",
  "category": "industry",
  "tags": [],
  "native": {
    "score": 75,
    "score_kind": "aihot_score",
    "reason": "……",
    "selected": true
  },
  "query": {
    "terms": ["具身智能"],
    "matched_terms": ["具身智能"],
    "relevance": 0.83,
    "freshness": 0.84,
    "rank_score": 84.65
  },
  "cluster_id": "82c131330fdd4c01",
  "also_seen_in": [],
  "duplicate_count": 1,
  "duplicate_of": null
}
```

## SQLite 存储

默认路径 `~/.topicovo/topicovo.db`；`--db PATH` 指定，`--no-db` 关闭。

| 表 | 作用 | 关键字段 |
| --- | --- | --- |
| `runs` | 每次运行 | `run_id`、`query`、`terms`、`days`、`sources`、`created_at`、`run_dir`、`counts` |
| `items` | 跨运行累积的条目 | `key`、`item_id`、`source_id`、`title`、`url`、`published_at`、`first_seen_at`、`last_seen_at`、`seen_count`、`last_rank_score`、`last_query` |
| `item_runs` | 运行与条目的关联 | `run_id`、`item_key`、`query`、`rank_score`、`matched_terms`、`seen_at` |

`items.key` = `SHA1(canonical_url)[:24]`，用于跨运行去重；同一 URL 被多次看到时只累加 `seen_count` 和 `last_seen_at`，不覆盖 `first_seen_at`。

常用查询：

```bash
topicovo history --query "机器人" --days 30
topicovo trend "机器人" --days 30
topicovo export --query "机器人" --out ./export.jsonl
```

### 内容项目表

内容工作流使用项目目录 + SQLite 索引：

| 表 | 作用 |
| --- | --- |
| `content_projects` | 项目元信息、状态、平台、输入 |
| `content_sources` | 项目来源 |
| `content_items` | 证据条目（含 `evidence_id` E01…） |
| `content_facts` | 原子事实/主张 + evidence_ids |
| `content_entities` | 公司/产品/人物/技术 |
| `content_topics` | 选题候选 + 状态/评分 |
| `content_outlines` | 大纲 + 版本 |
| `content_drafts` | 草稿 + 引用 + 主张台账 |
| `content_reviews` | 质量门结果 |
| `content_conversations` | 对话/事件 |
| `content_questions` / `content_answers` / `content_assumptions` | 问题卡、回答、默认假设 |
| `content_platform_variants` | canonical 草稿与平台变体 |
| `content_workflow_events` | 状态迁移与确认记录 |
| `content_receipts` | 模型调用/成本预留 |

项目目录：

```text
~/.topicovo/projects/<project_id>/
├── project.json
├── conversation.jsonl
├── sources.jsonl / items.jsonl / facts.jsonl / entities.json / coverage.json
├── topics.json
├── outlines/<id>.json
├── drafts/<id>.json / <id>.md / <id>-<platform>.md
├── reviews/<id>.json
└── exports/<id>-<platform>.md
```

## 质量门记录（0.7.x）

`reviews/R1.json` 是 canonical 草稿的审查记录，`reviews/<draft_id>.json` 是每个平台变体的独立审查记录。批准与导出都读这份记录，不认“曾经跑过一次 review”：

| 字段 | 作用 |
| --- | --- |
| `draft_id` | 这份记录审查的是哪份草稿；与草稿 ID 不一致时不能批准 |
| `content_sha256` | 草稿 Markdown 的内容哈希；草稿一改，原审查和原批准自动失效 |
| `verdict` | `PASS` / `PASS_WITH_GAP` / `FAIL`；`FAIL` 不能批准或导出 |
| `checks.source_diversity` | 按“同一原始报道”归并后的独立来源数；转载/镜像合并为一组 |
| `checks.number_issues` | 数值 + 单位匹配失败的数字；`1,000` 不会再命中 `100` |
| `checks.variants` | 每个平台变体的事实核查结果；任一 `FAIL` 会拉低 canonical 判决 |

平台变体导出前必须有自己的审查记录，且哈希与当前内容一致；`approve` 会把通过审查的变体一并标记为 `approved`，未通过或未审查的变体留在包外（`export-r2p` 的 `skipped_variants` 会记录原因）。

证据缺口豁免（`accept-gap`）写入 `accepted_gaps.fingerprint`：缺口清单或 `items.jsonl` / `facts.jsonl` 变化后，旧豁免返回 `accepted_stale`，项目重新被阻塞，需要用户再次确认。
