---
name: topicovo
description: Topicovo 内容生产工作流：从一篇文章、产品、公司、事件、人物、技术、政策或随机文本出发，先由 Agent 引导补齐平台/读者/目标，再扩展研究、建立证据账本、生成选题和大纲；用户确认后按公众号/小红书/知乎/X 等平台写成有引用的成稿。也保留关键词多信源 sweep、SQLite 时间序列、MCP/CLI。触发词：Topicovo、内容生产、选题、大纲、成稿、事件复盘、产品评测、公司观察、平台改写、公众号、小红书、知乎、多信源采集、研究素材、AIHOT 数据。
---

# Topicovo

Topicovo 是 ovo 家族的内容生产产品，**用户在自己的 Agent 里使用**；Skill/MCP 是主入口，CLI 是调试/headless。，内部引擎叫 **Signal**。它有两种用法：

1. **内容工作流**（主）：开放输入 → Agent 引导 → 研究 → 证据 → 选题 → 大纲 → 用户确认 → 平台成稿。
2. **关键词 sweep**（辅）：给关键词，跑一次多源采集，输出简报和 JSONL，写入 SQLite 时间序列。

**任务驱动，不做定时任务。内容工作流有四道人的门：任务卡、选题、大纲、成稿。**

## 先调用 next

每完成一步，先调用 `./scripts/topicovo next <project> --json`（MCP `topicovo_next`），按返回的 `next_tool` / `next_command` 继续。**不要硬编码流程。**

## 什么时候用

- 用户给一篇文章/链接/产品名/公司名/事件/一段随机文本，想写成内容。
- 用户说“帮我找选题/大纲/写一篇”，但还没想清楚平台、读者、角度。
- 用户要把同一篇内容改成公众号/小红书/知乎/X 版本。
- 用户要一份可追溯的证据清单，再决定写什么。
- 用户要关键词监测/资料收集（用 sweep）。

不用于：纯事实问答、直接洗稿、绕过付费墙、自动发布、无人值守写作。

## 快速开始（内容工作流）

```bash
# 1. 创建项目（开放式输入）
./scripts/topicovo start "具身智能最近很火，想写一篇行业分析" --project embodied

# 2. 查下一步（推荐）
./scripts/topicovo next embodied --json

# 或直接看下一组问题（最多 3 个）
./scripts/topicovo intake embodied

# 3. 回答问题（一次一个）
./scripts/topicovo answer embodied q_platform --value wechat
./scripts/topicovo answer embodied q_goal --value analysis
./scripts/topicovo answer embodied q_audience --value "AI 从业者与科技读者"

# 4. 看任务卡，确认后才研究
./scripts/topicovo task-card embodied
./scripts/topicovo confirm-task embodied

# 5. 先快速侦察 → host search → 完整研究
./scripts/topicovo research embodied --preview --sources radar,aihot
./scripts/topicovo search-plan embodied
# Agent 用自己的 WebSearch/WebFetch 按计划搜索，收集 URL 后：
./scripts/topicovo add-sources embodied --url "https://..." --url "https://..."
# 公司/产品/事件题材：官网、公告、财报页加 --kind official（否则证据门会判缺一手来源）
./scripts/topicovo add-sources embodied --kind official --url "https://company.example.com/press"
./scripts/topicovo research embodied --sources radar,aihot --days 30
./scripts/topicovo coverage embodied

# 证据不够时 next 会停在 research 并给出 gaps：
#   要么继续补 URL 后 add-sources，要么让用户明确接受缺口：
./scripts/topicovo accept-gap embodied --note "用户确认：先做内部判断，缺口在成稿里标注"

# 6. 选题 → 用户确认
./scripts/topicovo topics embodied --count 5
./scripts/topicovo select-topic embodied T1

# 7. 大纲 → 用户确认
./scripts/topicovo outline embodied --sections 5
./scripts/topicovo confirm-outline embodied O1

# 8. 按平台成稿
./scripts/topicovo draft embodied --platform wechat,xiaohongshu
./scripts/topicovo review embodied D1

# 9. 用户批准后导出
./scripts/topicovo approve embodied D1
./scripts/topicovo export-draft embodied D1 --platform wechat
./scripts/topicovo export-draft embodied D1 --platform wechat --format both --html-out ./wechat.html
./scripts/topicovo export-r2p embodied D1 --platform wechat --out ./r2p-package
```

离线/无模型时加 `--no-model`，会生成**骨架稿**并在草稿里标注；接入宿主模型或 API 后才生成完整长稿。

## Agent 引导协议（必须遵守）

### 一次最多 3 问

- 优先问对结果影响最大的：种子类型（仅歧义时）、平台、目标、读者、长度、角度。
- 能推断的不问；能默认的给默认；用户跳过就记录假设。
- 每个问题必须解释“为什么问”，给默认/示例。

### 先接住，再提问

- 先复述用户给的内容：“我听到的是……，对吗？”
- 不要求用户先分类；只有类型不明时才问“这是事件、产品、公司，还是一篇文章？”
- 用户只给链接：先抓取并复述标题/主题，再问“你想写它的哪个方面？”
- 用户给随机文本：给 3 个方向选项，不要求重写。

### 用户说“随便/你定/不想答”

- 选默认：公众号、3000 字、AI 从业者与科技读者、分析。
- 明确说假设：“先按这个走，任务卡出来你再看要不要改。”
- 写入 `assumptions`，不假装用户确认过。

### 四道门 + 证据门

| 门 | 命令 | 不通过 |
| --- | --- | --- |
| 证据 | `coverage` / `accept-gap` | 不生成选题 |
| 任务卡 | `task-card` / `confirm-task` | 不进入完整研究 |
| 选题 | `topics` / `select-topic` | 不生成大纲 |
| 大纲 | `outline` / `confirm-outline` | 不生成草稿 |
| 成稿 | `review` / `approve` | 不导出 |

**证据门**：`next` 在证据不足时停在 `research`。默认先补证据；只有当用户明确说“就这样写”时，才调用 `accept-gap` 并记录原因。**不要替用户接受缺口**，要把 gaps 原样告诉用户再问。

**不要自动选选题、不要自动确认大纲、不要自动批准草稿。**

### 话术

开场：

> 给我一段话、一个链接、一个名字都行。我先看看能挖出什么，再问你 2–3 个关键问题。

平台：

> 这篇主要发在哪？公众号和小红书的开头、长度、语气差别很大。不知道的话我先按公众号 3000 字走，后面可以再改。

用户说“随便”：

> 那我先定：公众号、3000 字、面向 AI 产品经理、偏分析。先按这个找料，任务卡出来你再看要不要改。

用户说“直接写”：

> 可以，但我先花一分钟给你一张任务卡和 5 条关键发现；方向不对现在改，比写完再改省时间。

## Host search（默认，不需要 API）

Topicovo 是 agent 产品，优先用宿主 Agent 的搜索：

1. `./scripts/topicovo search-plan embodied` → 得到查询和目的。
2. 用宿主 WebSearch/WebFetch/浏览器搜索这些查询；优先官方/一手，其次媒体，最后社区。
3. 收集 3–8 个 URL，跳过登录/付费墙。
4. `./scripts/topicovo add-sources embodied --url URL1 --url URL2`。
5. 再跑 `coverage`，报告缺口。

搜索 API 只在没有宿主搜索的 headless 场景做兜底，不是默认路径。

## 平台 profile

| 平台 | 默认长度 | 关键要求 |
| --- | --- | --- |
| `wechat` 公众号 | 3000 | 深度、小标题、引用、结尾互动 |
| `xiaohongshu` 小红书 | 600 | 钩子、短段、标签、首图建议 |
| `zhihu` 知乎 | 2500 | 问题式标题、论证、反方、引用 |
| `x` X/Twitter | 1200 | 5–12 条 thread，每条 ≤280 字符 |
| `blog` 博客/官网 | 3000 | SEO 标题、H2/H3、FAQ |
| `newsletter` | 1200 | 摘要 + 3–5 个 item + 链接 |
| `linkedin` | 1200 | 专业、克制、3–5 个 takeaway |
| `video` 视频脚本 | 1200 | 时间码、口播/画面分离 |

规则：**canonical draft + 变体**；事实、数字、引语、关键反证不变，只改结构/长度/语气/标题/CTA。

## 质量门

`review` 检查：

- 引用完整性：每个 `[E01]` 都存在。
- 未支持主张：数字/事实句没有引用。
- 数字/引语：是否能在证据原文找到。
- 来源多样性：至少 2 个独立来源。
- 平台 fit：长度、标题、段落、标签、thread 段数。
- 风险表述：涉嫌/据传/未证实/绝对化。

verdict：`PASS` / `PASS_WITH_GAP` / `FAIL`。FAIL 不能 `approve`。

## 关键词 sweep（保留）

```bash
./scripts/topicovo sweep "具身智能" --days 7 --limit 60
./scripts/topicovo sweep "机器人" --profile rsshub
./scripts/topicovo history --query "机器人" --days 30
./scripts/topicovo trend "机器人" --days 30
./scripts/topicovo feeds
```

## 输出

内容项目：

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

sweep 输出仍在 `runs/<时间>-<关键词>-<短id>/`。

## 边界

- 只做个人研究/内容生产；对外商业使用先确认各源条款（AIHOT 商业使用需书面授权）。
- 不抓全文、不绕付费墙、不伪造来源/引语。
- 不把模型生成的事实当证据；必须能在 `items.jsonl` 找到。
- 不做定时任务、不做自动发布。
- 搜索优先用宿主 Agent 能力；不要把搜索 API 当默认依赖。
- 公众号账号级 URL 只放本地配置，不提交仓库。
- Topicovo 仍在孵化/验证中，不对外宣称“可委托服务”。
