---
name: folovo
description: Folovo 内容生产工作流：从一篇文章、产品、公司、事件、人物、技术、政策或随机文本出发，先由 Agent 引导补齐平台/读者/目标，再扩展研究、建立证据账本、生成选题和大纲；用户确认后按公众号/小红书/知乎/X 等平台写成有引用的成稿。规范场景为 direct-polish（已有文章直接润色）、open-host-collaboration（宿主上下文与语义产物协作）、creative-deck-delivery（已批准稿生成创意静态 HTML，无 PPTX，视觉 QA 待完成）。也保留可选 `folovo signal` 采集插件（关键词多信源 sweep、SQLite 时间序列）、12 个高层 MCP 工具和真实盲评入口。触发词：Folovo、直接润色、文章润色、宿主协作、创意 deck、内容生产、选题、大纲、成稿、事件复盘、产品评测、公司观察、平台改写、公众号、小红书、知乎、多信源采集、研究素材、AIHOT 数据。
---

# Folovo → 已按「3+1 架构」并入 `Resovo`（研究出版/Deck）与 `Adovo`（营销文案合规），保留 `folovo` 兼容别名

> **2026-12-27 3+1 架构收敛说明**：原 Folovo 研究信号、证据账本、直通润色数字对账、深度报告与原生 HTML/PDF/DOCX/PPTX/`ovo.deck-review/1` 编译审查已完整并入 **`ovo-resovo`**（`ovo resovo` / `resovo-mcp`）；多平台营销脚本与落地页合规改稿已并入 **`ovo-adovo`**（`ovo adovo` / `adovo-mcp`）。历史命令 `folovo` 与 `folovo-mcp` 保持 100% 兼容转发。策略检索统一调用 **`ovo_strategy_search`**（`product: "resovo"` 或 `"adovo"`）。

## 首要 AI-Native 策略调度与版本绑定执行闭环（`resovo-mcp` / `ovo resovo` / 兼容别名 `folovo`）

1. **宿主语义理解与多路神经检索**：由宿主 AI 提取交付物意图、读者上下文与明确禁用项（如「只润色不改数字、不要做 PPT」），以 `structured_intent` 或 3–6 组症状/机制 `expanded_queries` 调用 **`ovo_strategy_search`**（`product: "resovo"`）或 `ovo_session_open`（必要时查阅 `ovo_experience_catalog`），自主权衡直通润色数字守恒（`folovo:direct-source-preserving-polish`）、多源独立证据门禁（`folovo:evidence-first-investigative-ledger`）与建设性单页收尾等经验。
2. **计划核验与类型化 DAG 执行（`ovo_session_check` → `ovo_session_commit` → `ovo_session_execute`）**：通过 `ovo_folovo_project_op` 管理持久化项目状态机（`start`、`add_evidence`、`mutate_context` 支持 `folovo.host-context/2` `patch|replace|remove` 并自动令旧审稿批准失效、`polish_parity` 原文数字多重集对账、`approve` 成稿 SHA-256 绑定具名批准、`export_proof`），以及原生导出 `export-html` / `export-deck` / `export-pdf` / `export-docx` / `export-pptx` 与 `ovo_folovo_review_deck`（`ovo.deck-review/1`）。
3. **动态观察与无感沉淀（`ovo_session_observe` / `ovo_experience_ingest`）**：用户改口或成稿修订触发局部节点失效重排；新增写作教训直接用自然语言通过 `ovo_experience_ingest` 入库，无需维护关键词表。它有两种用法：

1. **内容工作流**（主）：开放输入 → Agent 引导 → 研究 → 证据 → 选题 → 大纲 → 按模式确认 → 平台成稿。
2. **`folovo signal`**（可选插件）：需要关键词采集时，`folovo signal sweep` 跑一次多源采集，输出简报和 JSONL，写入 SQLite 时间序列；写作主链不依赖它。

**任务驱动，不做定时任务。任务卡和成稿始终由具名本人在交互式终端批准（`approve --actor <name>`，按提示输入 `APPROVE <draft> <指纹>`）；选题与大纲由谁确认取决于协作模式：`copilot` 由用户选选题、确认大纲，`delegated` 与 `managed` 由宿主按目标确认这两步。`watch run` 只是显式检查到期项目，不生成内容，也不是后台守护进程。已有原文的直接润色只确认任务与成稿，不制造中间候选。**

## 先调用 next

需要组合或插入任务时，用 `folovo next <project> --planning '{}'` 或 `folovo_next(project, planning={})` 获取候选与提案格式，核对材料后提交决定；已选任务见 `recommended_actions`，既有确认要求见 `workflow_gate`。每完成一步，可通过原生 `folovo status --dir <project>` / MCP `ovo_folovo_project_op`（`op="status"`）或 `folovo next <project> --json` 核查当前证据门禁、数字对账与版本批准状态，**不要硬编码流程**。

## 协作模式

默认 `copilot`。需要宿主代确认选题和大纲时，用 `folovo mode <project> delegated`；`folovo watch create <project> --interval-hours 24 --by <name>` 后，`folovo watch status` / `run` 显式检查到期项目。MCP 用 `folovo_project` 的 `action=mode` / `action=watch`。模式只改变谁确认中间产物；证据门、平台限制、数字核查和成稿批准在三种模式下完全相同。

## 已有材料与宿主委托

- 宿主已经知道读者、平台或产品信息时，用 `context <project> --file context.json`（MCP `folovo_context`，直接传 `context` 对象），不要重复问已知答案。嵌套字段有白名单；`constraints` 原生支持 `risk_posture`（默认 `constructive`：少说风险、聚焦把事做成、结尾一处写清「已有解法 + 需支持」；仅审计类任务设 `audit`）、`verbosity`（决策/deck 自动启用 `executive_concise`：大白话、短句、5 秒扫完、单一主口径、不跨节重复）、`disclosure_level`（`internal` / `board` / `external_pre_nda` / `public`）、`redline`（保密红线禁词表）与 `visual_assets`（真实产品图/样例素材清单）。这些规则会自动进入所有 `prompt`、`outline`、`draft`、`review`、`deck-brief` 与 `design-plan`，目标变化会让受影响的旧稿和审查失效。
- 精确修改用 `folovo.host-context/2`：`operations` 是按顺序执行的数组，每项为 `{"op":"patch|replace|remove","path":"/product/name","value":...}`；`remove` 不带 `value`。`patch /product` 只合并给定字段，`replace /urls` 替换整个数组，`remove /constraints/tone` 删除该约束，`replace` 空字符串也是有效修改。只有有效业务变化增加 revision；旧 revision 或 invalidated 产物必须按 `next` 从最早阶段重新生成，不能 review/approve/export/deck。旧 `/1` 上下文仍可使用。
- 宿主完成选题、大纲、成稿或平台改写时，用 `apply <project> <stage> --file response.json`（MCP `folovo_apply`，直接传 `response` 对象）。把所用 prompt pack 的 `host_context_revision` 原样放回 response；省略按 0 处理，项目更新后会拒绝旧响应。成稿和平台改写还要原样放回 `prompt_sha256` 与 `writing_engine`；apply 只接受已签发且 stage/platform/revision 匹配的绑定，不在提交时重载模块，没有已验证 prompt 的直接提交不记 Writing Engine 身份。来源身份可写在 provenance；这不替代质量门。
- 修改后重新 review 不等于重新 approve。export/deck 会核对当前 review ID、草稿/评审/批准内容哈希和批准 revision；变体也必须有自己的批准证据，不会静默退回 canonical。
- 已有文章只要求润色时，创建 `intent=polish` 项目，确认任务后直接提交 `draft`。`next` 会进入 review，不强迫重新研究、选题和大纲；成稿批准仍由用户完成。

## 场景入口（规范 ID）

先按用户手上的材料选择场景，再调用 `next`；不要为了套完整文章流程而制造研究、选题或大纲。

| 场景 | 什么时候进入 | 第一入口与预期输出 |
| --- | --- | --- |
| `direct-polish` | 用户已有文章，只要润色、压缩或按平台改写，不新增事实 | `./scripts/folovo start <article> --project polish --intent polish` → `./scripts/folovo confirm-task polish`；MCP 依次调用 `folovo_start`（设 `intent=polish`）→ `folovo_draft`（`action=confirm_task`）→ `folovo_apply` → `folovo_next`。确认任务后用 `prompt` / `apply` 或 `folovo_apply` 交草稿，`next` 直接进入 review。输出润色稿、原文数字核查与平台审查；最终批准、独立盲评、直接采用和 L2/L3 仍未验收。 |
| `open-host-collaboration` | 宿主已有读者/产品上下文，或已生成选题、大纲、草稿、平台稿 | `context` / `prompt` / `apply` / `next`；MCP `folovo_context` / `folovo_apply` / `folovo_next`。输出带上下文版本（revision）与来源记录的产物、选择性失效状态和下一步；独立跨宿主真实任务、具名结果验收和 L2/L3 仍未完成。 |
| `creative-deck-delivery` | 已有批准稿，需要宿主完成创意概念、视觉参考与自由页面 | `deck <project> D1 --tier creative`，再用 `--creative-file`；MCP `folovo_export`（`format=deck`）传 `creative`。输出 `creative-plan.json`、deck brief 和静态 `deck.html`（`pending_visual_qa`）；无 PPTX，独立视觉 QA、真实盲评、采用和 L2/L3 仍未完成。 |

真实比较从原生 `ovo eval` 开始，协议见下文「盲评与真实采用」。准备数据不等于独立评审或通过验收。

## 什么时候用

- 用户给一篇文章/链接/产品名/公司名/事件/一段随机文本，想写成内容。
- 用户说“帮我找选题/大纲/写一篇”，但还没想清楚平台、读者、角度。
- 用户要把同一篇内容改成公众号/小红书/知乎/X 版本。
- 用户要一份可追溯的证据清单，再决定写什么。
- 用户要关键词监测/资料收集（用 `folovo signal sweep`）。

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
./scripts/folovo approve embodied D1 --actor <name>
./scripts/folovo export-draft embodied D1 --platform wechat
./scripts/folovo export-draft embodied D1 --platform wechat --format both --html-out ./wechat.html
./scripts/folovo export-r2p embodied D1 --platform wechat --out ./r2p-package
./scripts/folovo export-draft embodied D1 --format editions --targets deck
```

离线/无模型时加 `--no-model`，会生成**骨架稿**并在草稿里标注；接入宿主模型或 API 后才生成完整长稿。

`deck` 是导出后的可选动作，不是第五道门。已有的结构草稿和专业版可使用清单声明的旧版渲染器。标准多版式 HTML 走 `export-draft --format editions --targets deck`；本次新生成的非空 HTML 与匹配的有效 `render-manifest.json` 同时存在才算渲染成功。导出记录实际模块与 executable 的完整身份哈希。`--tier creative` 生成 `creative-plan.json`（业务目标、受众、事实、缺口与分镜按证据填好，概念、母题、艺术指导和 3–5 张视觉参考留 `pending_author`）与不含固定页的 `deck-brief.json`；宿主按 pending 字段写完后提交概念、视觉参考及自由 HTML 页面到 `deck ... --creative-file creative.json`（MCP `folovo_export` 的 `format=deck` + `creative` 对象），生成实际 `deck.html`，状态为 `pending_visual_qa`。数字必须能在材料中找到；功能成功不等于视觉验收。不承诺 PPTX，不把 HTML 说成可编辑演示文件。导出同时返回 `layout_audit` 和 `deck_review`（`ovo.deck-review/1`：标题承诺数量与页面条目对账、字号下限、每页文字预算、深浅主题翻转、舞台居中与安全区、实测页/栏版心、卡片中部空洞、页脚重叠、破图、叙事节拍、图表与源锚点覆盖、主线页序、证据边界页位置）。创意档没有浏览器 measurements 时是 `UNCHECKED`，不是 `PASS`；error 级问题须写明 `audit_acknowledgement` 才可放行。改版前跑原生 `ovo folovo review-deck --input 新.json --diff-old 旧.json`。

## 原生多格式导出（HTML / Deck / PDF / DOCX / PPTX）

准备已审查批准的主稿，直接调用纯 Rust `folovo` / `ovo folovo`（无需安装任何 Python/pip 依赖）：

```bash
folovo export-html --input draft.md --out wechat.html --title "标题"
folovo export-deck --input slides.json --out deck.html
folovo export-pdf  --input draft.md --out report.pdf --title "标题"
folovo export-docx --input draft.md --out doc.docx --title "标题"
folovo export-pptx --input slides.json --out deck.pptx
```

MCP 使用 `folovo_export`，传 `format="editions"` 和 `targets=["wechat","blog","deck","pptx"]`。省略 targets 默认导出四种格式。用 `--out` 指定一个新目录，默认在项目 exports 下创建独立目录。任一目标缺少批准或渲染失败，整包停止，已有导出保留。

- `wechat.html` 是严格适配公众号编辑器的纯内联十六进制样式片段（无 `<style>` / CSS 变量 / CSS Grid，暗色主题自动映射为公众号浅底可读高对比，正文外链自动转脚标+文末纯文本 URL，宽表自动包手机端横向滚动容器，配图带居中图注并支持本地图内联）；`blog.html` 是带报头、宽屏悬浮目录、`<figure>` 图注、响应式表格、打印样式与 12 套主题即时切换的独立页面。
- `deck.html` 与 `deck.pptx` 按主稿或 `--platform` 指定的批准稿共同分页；文稿中带图片时自动切换为「左文右图画框」图文分栏（本地图自动 base64 内联 / PPTX 原生 `add_picture` 嵌入），支持 16 套跨界配色与 6 种图形母题。`prompt` 与 `review` 自动生成按章节绑定的 `visual_plan`（配图类型、比例与找图/生图 brief），`editions.json` 同时记录三端 `frontend_compat` 适配体检结果。
- **高审美 Studio Deck（反大众 AI 味 · 三段式艺术指导：内容定风格 → 风格选单一主色 → 配色定逐页设计路线）**：
  - **视觉方向校准铁律**：需要和用户确认视觉方向时，**禁止给出「暖白象牙+松针绿+琥珀金编辑风 vs 曜石黑+霓虹青/电光琥珀暗房风」大众 AI 二选一**。直接调用 `folovo deck --studio-directions`（或 MCP `folovo_export(format="studio_directions")`），向用户提供 **3 套来自时尚圈 / 建筑与独立出版展陈圈的差异化方向**：
    1. **建筑静奢画册**（`--style architectural-monograph --theme gallery-monolith`，The Row / Céline / 安藤忠雄 / Kinfolk：暖石膏纸面 + 炭墨衬线 + 美术馆朱砂 + 1px 四角裁切线 + 0px 锐角）；
    2. **先锋时装展陈**（`--style avant-garde-exhibition --theme runway-monochrome`，Maison Margiela / Acne Studios / 032c：展厅骨白 + 纯黑 1px 建筑网格 + `[01]` 等宽编号索引 + 国际克莱因钴）；
    3. **暗调高定哑光画廊**（`--style haute-couture-magazine --theme maison-oxblood`，Bottega Veneta / Saint Laurent / Dries Van Noten：烟熏胡桃黑哑光纸底、零蓝紫、零霓虹光斑 + 骨瓷米衬线 + 氧化暗红/古铜双线）。
  - **彻底禁用圆角套娃卡片、满屏 `999px` 胶囊标签、毛玻璃、暗场径向发光光晕、AI 蓝紫渐变，以及 2014 传统企业 PPT 骨架（顶部统一导航栏＋左上角标题＋四等分卡片/等宽竖栏＋空白半边悬浮小柱图）**；直接用 `folovo deck --studio spec.json --style <style> --theme <theme> --frameless --out ./out --pdf --pptx [--animate-pptx] --png-dir ./pngs --audit [--media-binding binding.json]`（MCP `folovo_export(format="studio", ...)`；完整目录见 `--studio-catalog`）。
  - ① 12 大风格原型（含 `brutalist-luxury-poster` 粗野静奢海报、`japanese-zen-editorial` 日系留白策展、`cinematic-campaign-lookbook` 电影感大片画册、`swiss-modular-press` 瑞士模块化出版，以及 `architectural-monograph` / `avant-garde-exhibition` / `haute-couture-magazine` 共 7 套先锋画册骨相，叠加原有 5 大传统风格）；② 从 39 色库按题材与个人偏好动态锁定**单一主色调**并自动派生同色系明度阶梯（`palette_drift` 拦截）；③ 21 种建筑/海报级无套娃路线——按场景自动调度 **10 套前沿画册版式**：`poster_manifesto_cover`（海报书脊封面）、`zen_vertical_cover`（日系纵排大字封面/章节页）、`cinematic_photo_overlay`（满幅大片叠字）、`editorial_index_toc`（独立杂志点线目录）、`editorial_asymmetry`（39/61 错位瑞士广幅栏）、`swiss_bento_editorial`（0px 互锁模块化破格 Bento）、`monolith_stat_hero`（138px 雕塑单数字大看板）、`lookbook_bleed`（37/63 满幅出血画册跨页）、`editorial_timeline_spine`（MoMA 展墙横轴时间线）、`colophon_poster`（印刷版权页收官），同时保留原有 11 套路线（`route_monotony` 与 `legacy_card_overuse` 双重拦截）；内置 32 图标与 27 种业务原生 SVG（`visual_kind_overuse` 拦截）。PPTX 自动嵌入 2× PNG 或循环 GIF；单图渲染用 `folovo media render`。
- **舞台 Keynote 自动动效策略（演讲是剧场，不是仿真实验 · 无框展陈 + 丝滑自动演进）**：在 `ovo.deck-studio/1` 中按 `delivery_mode`（`stage_keynote` / `executive_read` / `qa_sandbox`）决策呈现（详见 `docs/03-表达与演示产品策略-v1-20261222.md`）：舞台路演与发布默认 `layout="keynote_motion"`（左 34% 极简大标题＋一句判断＋单条硬指标，右 66% 无框 16:9 动效主舞台，**不塞多余卡片**）并保持 `autoplay=True, minimal=True`，讲者只按 `→` 即可自动演进（100% 离线单文件、CSP `connect-src 'none'`、严禁 Agent 自由拼接 `<script>`，时尚/建筑风格或 `--frameless` 自动剥离厚重卡片框）：① `frame_scrubber`（`mode="panorama"` 60fps 真球面 360° 自动巡航；`mode="sequence"` 多机位/过程序列自动往返推轨）；② `before_after_slider`（自动扫幕前后对比）；③ `scenario_morph`（零滑块多阶段滚动数字自动演进）。**严禁在舞台页堆砌 ≥3 个手动滑块的 `param_simulator`**（仅在用户明确要求现场试算器且 `delivery_mode="qa_sandbox"` 时启用，`visual_eval` 自动拦截 `simulation_lab_on_stage` / `interactive_stage_crowding` / `manual_controls_on_stage`）。配合 `--media-binding`（`ovo.media-binding/1`）在构建期实读本地文件校验 SHA-256 并拦截路径穿越/符号链接逃逸。
- `editions.json` 记录各目标所用的稿件、审查、内容哈希、区块、引用、分页、对象坐标和文件哈希。区块标识基于内容和同内容出现次数。输出等待视觉复核，公众号还需在编辑器检查链接与图片。此命令只写本地文件。

## 专业交付闭环（deck 之后）

`deck` 产出文件，不等于可以交付。deck 之后用 `delivery` 把「内容覆盖 → 叙事主线 → 设计请求 → 设计检查 → Ready / Accepted」串起来；`next` 会在第一次建立 delivery 产物后自动接管。

```bash
# 1. 内容覆盖：每个 BP 问题是否上页面、缺什么、为什么省略
./scripts/folovo delivery coverage <project>
./scripts/folovo delivery coverage-check <project> --gold coverage-gold.json

# 2. 叙事主线与 page-intent（不是每页都必须有 claim）
./scripts/folovo delivery spine <project>

# 3. 生产路径：standard / freeform / hybrid
./scripts/folovo delivery path <project>

# 4. 设计请求：参考、覆盖项、page-intent、design_plan（主题 + 原语）与约束
./scripts/folovo delivery request <project> --references references.json

# 5. 测量与检查：产品自己跑 headless Chrome，不信任宿主自报
./scripts/folovo delivery measure --html deck.html --out measurements.json
./scripts/folovo delivery check <project> --result design-result.json --measure
./scripts/folovo delivery pdf-check --pdf deck.pdf --expect-pages 34 --out pdf-check.json

# 5b. 已有 HTML / PPTX deck 独立审计与改版对比（无需从头跑完整文章项目）
./scripts/folovo delivery audit deck.html --redline redline.json --pdf-out deck.pdf --png-dir ./rendered --json
./scripts/folovo delivery audit presentation.pptx --redline redline.json --json
./scripts/folovo delivery diff old.pptx new.pptx --json

# 6. Ready 与用户接受
./scripts/folovo delivery ready <project>
./scripts/folovo delivery accept <project> --actor roy
./scripts/folovo delivery accept <project> --actor roy --reject --reason "images not relevant"
./scripts/folovo delivery false-ready
```

规则：

- `coverage` 是生产侧清单；评测必须用独立的 `coverage-gold.json` 对账，不能自己出题自己判。
- `covered` 需要「页面 + 证据」；只有大纲或只有事实记 `partial`。
- `design-check` 只检查合同与测量：参考至少 3 条且有 analysis/use、结果有 renderer 身份、页面有 intent/takeaway、覆盖项有映射、有 measurements。缺测量是 `unchecked`，不是 PASS。
- `design_request.json` 带 `theme` 与 `design_plan`：按任务意图和格式选 4–8 个原语；DOCX/PDF 不含动效，HTML 才允许 1.5 屏以内的 sticky；计划是设计起点，不是审美结论。
- `delivery measure` 让产品自己用 headless Chrome 测量 `data-deck-layout`，写出 `measurement_source`（browser + HTML SHA-256）；`check --measure` 会覆盖宿主自报的 measurements。测量仍可被伪造，但不再默认信任宿主数字。
- `delivery audit` 直接审计任意已有 `.html` 或 `.pptx` deck（HTML 自动注入无损测量探针，PPTX 零依赖直读 XML），统一执行 `ovo.deck-review/1`（含字段别名防假通过、保密红线扫描、内部编号/修改自述泄露、防御性风险页堆积、跨页非相邻重复、高管多口径术语、连续纯文字视觉荒漠检查），并可一键导出矢量 PDF + 逐页 PNG；`delivery diff` 对比两版 `.pptx`/`.html`/`.json` 的增删移改页与新增 error，防止覆盖本地人工修改。MCP 通过 `folovo_status(action="delivery", delivery_action="audit"|"diff")` 暴露同一能力。
- 多赛道商务 HTML deck 支持在页面声明 `track`（如 `common` / `film` / `embodied` / `llm`），内置壳（`ovo_content.slide_renderer.render_measured_deck`）自动提供切赛道筛选栏、重排页码与「导出当前 PDF」，并支持 `?hud=0&slide=N` 无噪点逐页截图。
- `design-check` 会加载 deck 文档并自己重跑 `ovo_content.deck.review`，不信任宿主提交的 verdict；没有 deck 文档直接 block。
- `pdf-check` 检查页数、可抽取中文字符、替换字符和空页；HTML 通过不等于 PDF 可交付。
- 有图/图表的页面必须声明 `visual.subject / carries / source`；缺一项即 error。它不判断美，但能防“图很好看但和业务无关”。
- `delivery_required` 只对 BP/deck/pitch、creative/professional tier 或 deck/design/report 格式启用完整门；普通文章、单页草稿不强制走六步。
- `Ready` 必须同时有 coverage-check 和 design-check；`Ready` 后被用户拒绝会写一条 `false_ready`。
- `Accepted` 必须有真实的人或使用记录；不能由生产 Agent 自填。
- `renderer` 记录实际渲染身份。缺设计能力时返回 `blocked` / `missing`。

## 盲评与真实采用

比较内容或视觉候选时，使用同一核心的五个动作：CLI `evaluation prepare|submit|reveal|adopt|report`；`python3 -m ovo_eval`；Folovo 只保留一版 `folovo evaluation` 迁移提示，盲评不再暴露为 MCP 工具。

- `prepare` 的每个候选必须同时提供原始 `path` 和单独、已授权的盲化 `review_path`（CLI 用成对的 `--candidate` / `--review`）。缺盲化版本就停止。公开包只含盲化字节、随机不透明 ID 和相对文件名；原始字节、双重 hash 与身份映射留在 `private/`。
- `submit` 只接受真实独立人类评审人的身份与独立性声明，且在 reveal 前锁定全部候选的评审，并写入独立协调者 hash 链。**不得把生产 Agent 自己的评审当作独立验收**，不得代替人类声明、打分或采用。
- 视觉验收必须提交实际渲染页的全尺寸图和 contact sheet 的路径及 SHA-256；每张全尺寸图明确声明它描绘当前 packet，contact sheet 明确覆盖所评 page IDs，并记录可用的 render/capture 上下文。缩略图或无关图不算证据；任何 hard failure 都使该候选不可采用。
- `revealed.json` 只是派生缓存，report/reveal/adopt 都从已验证映射、原始文件和锁定评审重新计算。没有真实评审时保持 `not_run` / `pending_human_review`，分数与未提供值为 `null`。`direct` / `edit_then_use` / `rejected` 只记录真实决定；`direct` 的实际采用文件必须匹配私有映射里的原始候选 hash，而不是盲化版本 hash。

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

- 开场：「给我一段话、一个链接、一个名字都行。我先看看能挖出什么，再问你 2–3 个关键问题。」
- 平台：「这篇主要发在哪？公众号和小红书的开头、长度、语气差别很大。不知道的话我先按公众号 3000 字走，后面可以再改。」
- 随便：「那我先定：公众号、3000 字、面向 AI 产品经理、偏分析。先按这个找料，任务卡出来你再看要不要改。」
- 直接写：「可以，但我先花一分钟给你一张任务卡和 5 条关键发现；方向不对现在改，比写完再改省时间。」

## Host search（默认，不需要 API）

Folovo 是 agent 产品，优先用宿主 Agent 的搜索：
1. `./scripts/folovo search-plan embodied` → 得到查询和目的。
2. 用宿主 WebSearch/WebFetch/浏览器搜索，优先官方/一手，其次媒体，最后社区。
3. 收集 3–8 个 URL（跳过登录/付费墙）→ `./scripts/folovo add-sources embodied --url URL1 --url URL2` → 再跑 `coverage` 报告缺口。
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

## 关键词采集（可选插件）

```bash
./scripts/folovo signal sweep "具身智能" --days 7 --limit 60
./scripts/folovo signal history --query "机器人" --days 30
./scripts/folovo signal trend "机器人" --days 30
```

## 输出

内容项目在 `~/.folovo/projects/<project_id>/`：`project.json`、`conversation.jsonl`、`items.jsonl / facts.jsonl / entities.json / coverage.json`、`topics.json`、`outlines/`、`drafts/`、`reviews/`、`exports/`。`signal sweep` 输出仍在 `runs/<时间>-<关键词>-<短id>/`。

## 边界

- 只做个人研究/内容生产；对外商业使用先确认各源条款（AIHOT 商业使用需书面授权）。
- 不抓全文、不绕付费墙、不伪造来源/引语。
- 不把模型生成的事实当证据；必须能在 `items.jsonl` 找到。
- 不做定时任务、不做自动发布。
- 搜索优先用宿主 Agent 能力；不要把搜索 API 当默认依赖。
- 公众号账号级 URL 只放本地配置，不提交仓库。
- Folovo 处于 **early preview**，L2/L3 **未通过**，**不是委托服务**；仍在孵化/验证中，不对外宣称“可委托服务”。


## AI-Native Strategy & Execution Loop (v4 Rust Core)

当通过 `ovo` CLI 或 MCP（`folovo-mcp` / `ovo mcp`）处理开放式内容生产、改稿或视觉 deck 任务时，由宿主 AI 自主完成以下闭环，无需用户指定策略 ID 或手写扩展词：

1. **语义理解与重构（宿主负责）：** 准确区分正向交付物（允许多交付物并行）与禁用范围（含双重否定与条件转折），自主生成 3–6 个症状/方法维度的 `expanded_queries` 与权威 `exclusions`，不依赖底层关键词规则猜测否定。
2. **开启会话与取回经验（`ovo_session_open` / `ovo_strategy_search`）：** 传入 `expanded_queries`、`facts`、`exclusions` 取回相关经验与反例；候选稀疏或语义边界不清时主动调用 `ovo_experience_catalog` 审阅全量目录。
3. **组合方案与硬约束核验（`ovo_session_check` → `ovo_session_commit`）：** 自由选用 0 条/多条目录策略（`choices`）或提出库外方案（`novel_proposals`），为每个动作节点绑定 `strategy_ids` 与 `depends_on`，交由 Rust 核验 URL 白名单、`ovo.deck-review/1` 版式审查及交付门禁。
4. **动态观察与重排（`ovo_session_observe`）：** 用户改口、新增禁用要求或审稿反馈到达时，通过 `ovo_session_observe` 写入新事实/禁令，仅重排返回的 `invalidated_nodes` 与其下游依赖。
