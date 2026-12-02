---
name: folovo
description: Folovo 内容生产工作流：从一篇文章、产品、公司、事件、人物、技术、政策或随机文本出发，先由 Agent 引导补齐平台/读者/目标，再扩展研究、建立证据账本、生成选题和大纲；用户确认后按公众号/小红书/知乎/X 等平台写成有引用的成稿。也保留关键词多信源 sweep、SQLite 时间序列、MCP/CLI，以及可选的静态 deck 输出（需 My Voice）。触发词：Folovo、内容生产、选题、大纲、成稿、事件复盘、产品评测、公司观察、平台改写、公众号、小红书、知乎、多信源采集、研究素材、AIHOT 数据。
---

# Folovo

Folovo 是 OVO Lab 产品线的内容生产产品，**用户在自己的 Agent 里使用**；Skill/MCP 是主入口，CLI 是调试/headless。，内部引擎叫 **Signal**。它有两种用法：

1. **内容工作流**（主）：开放输入 → Agent 引导 → 研究 → 证据 → 选题 → 大纲 → 用户确认 → 平台成稿。
2. **关键词 sweep**（辅）：给关键词，跑一次多源采集，输出简报和 JSONL，写入 SQLite 时间序列。

**任务驱动，不做定时任务。完整文章有任务卡、选题、大纲、成稿四道人的门；已有原文的直接润色只确认任务与成稿，不制造中间候选。**

## 先调用 next

每完成一步，先调用 `./scripts/folovo next <project> --json`（MCP `folovo_next`），按返回的 `next_tool` / `next_command` 继续。**不要硬编码流程。**

## 已有材料与宿主委托

- 宿主已经知道读者、平台或产品信息时，用 `context <project> --file context.json`（MCP `folovo_context`，直接传 `context` 对象），不要重复问已知答案。嵌套字段有白名单；目标变化会让受影响的旧稿和审查失效。
- 宿主完成选题、大纲、成稿或平台改写时，用 `apply <project> <stage> --file response.json`（MCP `folovo_apply`，直接传 `response` 对象）。来源身份可写在 provenance；这不替代质量门。
- 已有文章只要求润色时，创建 `intent=polish` 项目，确认任务后直接提交 `draft`。`next` 会进入 review，不强迫重新研究、选题和大纲；成稿批准仍由用户完成。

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
./scripts/folovo start "具身智能最近很火，想写一篇行业分析" --project embodied

# 2. 查下一步（推荐）
./scripts/folovo next embodied --json

# 或直接看下一组问题（最多 3 个）
./scripts/folovo intake embodied

# 3. 回答问题（一次一个）
./scripts/folovo answer embodied q_platform --value wechat
./scripts/folovo answer embodied q_goal --value analysis
./scripts/folovo answer embodied q_audience --value "AI 从业者与科技读者"

# 4. 看任务卡，确认后才研究
./scripts/folovo task-card embodied
./scripts/folovo confirm-task embodied

# 5. 先快速侦察 → host search → 完整研究
./scripts/folovo research embodied --preview --sources radar,aihot
./scripts/folovo search-plan embodied
# Agent 用自己的 WebSearch/WebFetch 按计划搜索，收集 URL 后：
./scripts/folovo add-sources embodied --url "https://..." --url "https://..."
# 公司/产品/事件题材：官网、公告、财报页加 --kind official（否则证据门会判缺一手来源）
./scripts/folovo add-sources embodied --kind official --url "https://company.example.com/press"
./scripts/folovo research embodied --sources radar,aihot --days 30
./scripts/folovo coverage embodied

# 证据不够时 next 会停在 research 并给出 gaps：
#   要么继续补 URL 后 add-sources，要么让用户明确接受缺口：
./scripts/folovo accept-gap embodied --note "用户确认：先做内部判断，缺口在成稿里标注"

# 6. 选题 → 用户确认
./scripts/folovo topics embodied --count 5
./scripts/folovo select-topic embodied T1

# 7. 大纲 → 用户确认
./scripts/folovo outline embodied --sections 5
./scripts/folovo confirm-outline embodied O1

# 8. 按平台成稿
./scripts/folovo draft embodied --platform wechat,xiaohongshu
./scripts/folovo review embodied D1

# 9. 用户批准后导出
./scripts/folovo approve embodied D1
./scripts/folovo export-draft embodied D1 --platform wechat
./scripts/folovo export-draft embodied D1 --platform wechat --format both --html-out ./wechat.html
./scripts/folovo export-r2p embodied D1 --platform wechat --out ./r2p-package

# 10. 可选：已批准稿 → 静态演示稿（需要 My Voice）
./scripts/folovo deck embodied D1 --theme executive-editorial
```

离线/无模型时加 `--no-model`，会生成**骨架稿**并在草稿里标注；接入宿主模型或 API 后才生成完整长稿。

`deck` 是导出后的可选动作，不是第五道门。结构草稿和专业版读取已批准稿及证据，由 My Voice 组件渲染。`--tier creative` 生成 `creative-plan.json`（业务目标、受众、事实、缺口与分镜按证据填好，概念、母题、艺术指导和 3–5 张视觉参考留 `pending_author`）与不含固定页的 `deck-brief.json`；宿主按 pending 字段写完后提交概念、视觉参考及自由 HTML 页面到 `deck ... --creative-file creative.json`（MCP `folovo_deck` 的 `creative` 对象），生成实际 `deck.html`，状态为 `pending_visual_qa`。数字必须能在材料中找到；功能成功不等于视觉验收。不承诺 PPTX，不把 HTML 说成可编辑演示文件。导出结果同时包含 `layout_audit`（过密、过空、连续重复组件、缺失讲者备注）和 `deck_review`（`ovo.deck-review/1`：标题承诺数量与页面条目对账、字号下限、每页文字预算、深浅主题翻转、舞台居中与安全边距、源材料要点覆盖、主线小节页序，以及证据边界只能出现在最后一页且不超过一页）。正文页讲结论和论证，不逐页重复“未验证/不证明/缺口”；证据边界统一放在最后一页。创意档提交带 error 级问题时会被拒绝；确需放行时在提交里写 `audit_acknowledgement` 说明理由，理由会随稿留档。改版前先跑 `python3 -m ovo_content deck diff 旧.json 新.json`，确认没有删掉上一版的页面、主张或证据。

宿主提交自由页面时，建议同时提交 `deck` 合同：`canvas`、`type_scale`、`anchors`（源材料里必须被承接的要点）、`spine`（小节 → 判断 → 页序）、`narrative`（BP 用 investor 十节：问题/客户/方案/证据/市场/竞争/模型/进展/团队/融资；产品叙事用七节点）；每页可声明 `section`、`role`、`theme`、`claim`、`items`、`claim_items`、`covers`、`visual`、`notes`、`min_font_px`、`geometry`。只交 HTML 也能导出，但审查只能看到页面本身；声明越完整，越能在渲染前发现「标题写 7 个、页面只排 3 个」「深浅逐页交替」「内容掉出安全边距」这类问题。

字号与版心无法从静态 HTML 判定。只交 HTML 时 `deck_review` 会返回 `UNCHECKED` 并列出 `unchecked` 维度，**不会给 PASS**。要看这两项：用浏览器打开 `deck.html`，读取 `window.__deckLayout`（每页 `top/bottom/left/right`、`body_font_px`、`overflow`、左右栏 `regions`、`card_gap`、`footer_top`、`broken_media`；`?audit=1` 会在控制台打印表格），作为 `deck.measurements` 重新提交。正文低于 18px（1600 宽画布）、整页内容不足画布 50%、某一栏不足 50%、卡片中部空白超过 55%、正文压到页脚、图片加载失败或越出画布都会判 `FAIL`；`window.__deckLayout` 同时给出左右栏的字号与版心，避免整页平均掩盖「右栏很小、右下角空着」。

## 盲评与真实采用

比较内容或视觉候选时，使用同一核心的五个动作：CLI `evaluation prepare|submit|reveal|adopt|report`；MCP `folovo_evaluation_prepare` / `folovo_evaluation_submit` / `folovo_evaluation_reveal` / `folovo_evaluation_adopt` / `folovo_evaluation_report`。

- `prepare` 只接收用户已授权的输出文件。评审包使用随机不透明 ID，原始路径和身份映射留在 `private/`；不要把私有映射交给评审人。
- `submit` 只接受真实独立人类评审人的身份与独立性声明，且在 reveal 前锁定全部候选的评审。**不得把生产 Agent 自己的评审当作独立验收**，不得代替人类声明、打分或采用。
- 视觉验收必须提交实际渲染页的全尺寸图和 contact sheet 的路径及 SHA-256；任何 hard failure 都使该候选不可采用。功能生成成功不等于视觉通过。
- 没有真实评审时保持 `not_run` / `pending_human_review`，分数与未提供值为 `null`。`reveal` 后才能记录 `direct` / `edit_then_use` / `rejected`；`direct` 必须提供实际采用文件，且其 hash 与选中候选完全一致。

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

Folovo 是 agent 产品，优先用宿主 Agent 的搜索：

1. `./scripts/folovo search-plan embodied` → 得到查询和目的。
2. 用宿主 WebSearch/WebFetch/浏览器搜索这些查询；优先官方/一手，其次媒体，最后社区。
3. 收集 3–8 个 URL，跳过登录/付费墙。
4. `./scripts/folovo add-sources embodied --url URL1 --url URL2`。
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

**业务语言**：先写谁做什么、结果是什么；标题写判断不写主题。删掉「赋能 / 助力 / 打造 / 闭环 / 抓手 / 全链路 / 端到端 / 生态 / 护城河 / 无缝 / 一站式 / 强大 / 领先」，不用「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」。`review` 会附带共享层的 `language` 检查：内部术语算 fail，空话和翻译腔算 warn。

## 关键词 sweep（保留）

```bash
./scripts/folovo sweep "具身智能" --days 7 --limit 60
./scripts/folovo sweep "机器人" --profile rsshub
./scripts/folovo history --query "机器人" --days 30
./scripts/folovo trend "机器人" --days 30
./scripts/folovo feeds
```

## 输出

内容项目：

```text
~/.folovo/projects/<project_id>/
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
- Folovo 仍在孵化/验证中，不对外宣称“可委托服务”。
