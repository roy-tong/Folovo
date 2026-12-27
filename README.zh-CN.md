# Folovo

<p><a href="README.md">English</a> | <b>简体中文</b></p>

> [!IMPORTANT]
> **产品线整合公告（2026-12）：** Folovo 的能力已按真实业务场景拆解并入 OVO Lab 主线产品：多渠道营销文案、广告脚本与商品承接页改稿已内化至 **[Adovo (`roy-tong/Adovo`)](https://github.com/roy-tong/Adovo)**；多源行业信号采集、证据简报、长文润色与静态 HTML Deck 编译已整体并入 **[Resovo (`roy-tong/Resovo`)](https://github.com/roy-tong/Resovo)**（[Resovo 产品页](https://roy-tong.github.io/ovo/resovo/)）。本仓库保留作兼容归档参考。

**把信号变成可交付的作品。**

Folovo 是 agent 原生的专业信息与内容运营产品。你可以给一篇文章、一个产品、一家公司、一个事件，或者一段还没想清楚的想法。你的 agent 用 Folovo 找证据、提选题、搭大纲，再按你真正要发布的平台成稿。同一套证据账本，可以继续生成静态 deck；也可将批准稿导出为公众号片段、博客页面和可编辑的 PPTX 文字稿。

它不是通用写作工具，也不是一个让你写得更快的 prompt 外壳。它保留证据账本，在证据不够时停下来，并让你确认任务和成稿。选题与大纲由谁确认，取决于你选择的协作模式。

[OVO Lab 统一官网](https://roy-tong.github.io/ovo/) · [Folovo 产品页](https://roy-tong.github.io/ovo/folovo/) · [快速开始](docs/quickstart.md) · [能力状态](docs/feature-status.md)

**关注进展：** [X @elliwoodtong](https://x.com/elliwoodtong) · [加入 OVO Lab Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Folovo/actions/workflows/tests.yml/badge.svg)](https://github.com/roy-tong/Folovo/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Status](https://img.shields.io/badge/status-early%20preview-orange)](docs/feature-status.md)

## 为什么做这件事

写作本身不再是瓶颈。任何人都能在一分钟内生成两千字。真正稀缺的是写作之前的部分：哪个选题值得发，材料到底说了什么，哪些来源互相矛盾，哪些句子经不起核对。

这就是**内容生产缺口**。文本越便宜，缺口越大。通用 agent 能按 prompt 交一篇稿；它不会告诉你，最漂亮的那句话没有证据，两个来源的数字对不上，或者你选的平台会惩罚你现在的结构。

Folovo 把证据和人的判断放进生产线，而不是留到成稿之后再补。

## 它做什么

1. **从任何输入开始。** 链接、产品、公司、事件、人物、技术、政策，或者一段自由文本。每轮最多问三个问题，并解释为什么问。
2. **建立证据账本。** 先用你配置的信源扩展种子，再把搜索计划交给宿主 agent 自己的 WebSearch/WebFetch。每条事实保留来源、引文和边界。
3. **提选题，再搭大纲。** 给出 3–5 个有证据支撑的角度，附判断、缺口和风险。`copilot` 模式下你选一个并确认大纲；`delegated` 或 `managed` 模式下，宿主可以按你交代的目标确认这两步。
4. **按平台成稿。** 公众号、小红书、知乎、X、博客、Newsletter、LinkedIn 或视频脚本。每个平台有自己的长度、结构和段落上限；不合规的稿子会被质量门拦下。
5. **发布前过质量门。** 引用完整性、无依据陈述、全文数字核对、来源多样性、平台适配。你批准后才导出。
6. **把已批准稿变成演示稿（可选）。** Folovo 用同一份证据账本生成五页 deck brief；装了 My Taste 时再渲染成静态 HTML：封面、论证结构、交付物、结论，以及最后一页一个紧凑的证据边界。brief 保留证据编号和缺口；导出同时返回两层检查：本地 `layout_audit` 标记过密、过空或连续重复的页面；共享层 `deck_review`（`ovo.deck-review/1`）对账「标题承诺的数量与页面实际条目」、检查字号下限与每页文字预算、左右栏的字号与版心、卡片中部空洞、正文是否压到页脚、深浅主题翻转频率、舞台是否居中并在安全边距内、声明的源材料要点与主线小节是否真的落到了页面上，并拒绝出现在收尾之前、超过一页或篇幅过长的证据边界页。同一套审查还接受叙事契约（投资人十节，或七节点主链）并标出缺失节拍、长篇无图表、正文仍是 AI 空话或内部术语的页面；改版用 `python3 -m ovo_content deck diff 旧.json 新.json` 对比删页、加页与主张变化。创意档若没有浏览器实测数据，会报 `UNCHECKED` 而不是 `PASS`；外壳把每页的实测版心与字号放在 `window.__deckLayout`，回填为 `deck.measurements` 后才判字号与版心。出现 error 级问题会被拒绝，宿主须写明 `audit_acknowledgement` 才能放行。原生 PPTX 文字稿走多版式导出。自动 deck 是**结构草稿**：证据和页序已就位，但对外 BP、发布会或品牌材料仍需 My Taste 的 Creative Direction 重做视觉。

## 场景入口

公开能力 manifest 与这些文档使用同一组场景 ID。Folovo 仍是 **early preview**，L2/L3 验收**未通过**，且**不是委托服务**。

| 场景 | 入口 | 预期输出与尚缺验收 |
| --- | --- | --- |
| `direct-polish` | CLI `start --intent polish` → `confirm-task` → `prompt` / `apply` → `next`；MCP `folovo_start` → `folovo_draft`（`action=confirm_task`）→ `folovo_apply` → `folovo_next` | 润色稿、原文数字检查和平台审查，不重复研究、选题或大纲。仍缺具名批准、独立盲评、直接采用和 L2/L3。 |
| `open-host-collaboration` | CLI `context` / `prompt` / `apply` / `next`；MCP `folovo_context`、`folovo_apply`、`folovo_next` | 绑定 revision 的宿主产物、来源记录、选择性失效和当前下一步。仍缺独立跨宿主真实任务验收、具名结果验收和 L2/L3。 |
| `creative-deck-delivery` | CLI `deck --tier creative`、`--creative-file`；MCP `folovo_export` 的 `format=deck` 与 `creative` | `creative-plan.json`、deck brief 和归属宿主的静态 `deck.html`，状态 `pending_visual_qa`；无 PPTX。仍缺独立视觉 QA、真实盲评、采用和 L2/L3。 |

真实比较使用 `python3 -m ovo_eval`（盲评引擎已迁至 ovo-lab），并按[评测协议](docs/evaluation.md)执行。准备阶段保持 `not_run` / `pending_human_review`；生产 Agent 不能自填独立评审或采用。

## 一次导出公众号、博客和演示稿

准备已审查批准的主稿和所需平台稿。在仓库中安装可选依赖 `python3 -m pip install '.[editions]'`，再运行以下命令。

```bash
folovo export-draft PROJECT D1 --format editions --targets wechat blog deck pptx
```

MCP 使用 `folovo_export`，传 `format="editions"` 和 `targets=["wechat","blog","deck","pptx"]`。省略 targets 默认导出四种格式。用 `--out` 指定一个新目录，默认在项目 exports 下创建独立目录。任一目标缺少批准或渲染失败，整包停止，已有导出保留。

- `wechat.html` 是适合粘贴到公众号编辑器的内联样式片段，`blog.html` 是带响应式排版和章节导航的独立页面。两者按平台读取获批文案。缺少博客变体时可只选 `--targets wechat deck pptx`。
- 公众号阅读页不执行 SMIL/JS 时，用 `folovo media gif --title "点击卡片查看" --detail "这是点击后显示的内容" --out click.gif` 生成点击互动循环动图（需要 `python3 -m pip install '.[gif]'`）；真实点击交互请用 H5/小程序链接。
- `deck.html` 与 `deck.pptx` 按主稿或 `--platform` 指定的批准稿共同分页。HTML 演示由 `ovo_content` 内置渲染器生成。设置 `FOLOVO_MYTASTE_HOME` 可加载本机 My Taste 的设计令牌。PPTX 使用原生文本框和来源链接。演示版将表格转为逐行文字，图片采用替代文字或链接，原链接进入清单和讲者备注。自由构图请使用 `deck --tier creative`。
- `editions.json` 记录各目标所用的稿件、审查、内容哈希、区块、引用、分页、对象坐标和文件哈希。区块标识基于内容和同内容出现次数。输出等待视觉复核，公众号还需在编辑器检查链接与图片。此命令只写本地文件。

## 门是怎么卡的

Folovo 在该慢的地方故意慢。

- **证据门。** 进入选题前，外部证据至少 4 条、独立来源至少 3 个；公司、产品、事件题材还需要一手来源。证据不够时 `next` 会停下来展示缺口。你可以写明理由后显式接受，缺口仍会留在 coverage 和 review 里。
- **人的门。** 任务卡和成稿始终需要明确批准。选题与大纲是否由人确认取决于模式：`copilot` 让你选题并确认大纲；`delegated` 和 `managed` 让宿主按目标确认这两步。证据是否充分、平台硬约束、数字核查和成稿批准不随模式改变。直接润色只确认任务与成稿，不为了满足状态机伪造中间候选。
- **平台硬约束。** 超过平台长度或段落上限，是质量门失败，不是一条 warning。

## 三种形态

同一套行为，三种入口。按你的 agent 支持的方式选。

| 形态 | 入口 | 适合 |
| --- | --- | --- |
| Skill | [`skills/folovo/SKILL.md`](skills/folovo/SKILL.md) | 在 Claude Code、Codex、Kimi Code 等能加载 skill 的 agent 里跑完整流程 |
| MCP | `folovo-mcp`（stdio，零依赖） | 偏好 MCP 工具调用的 agent |
| CLI | `folovo` | 调试、headless 运行和脚本化检查 |

CLI、MCP 和 Skill 调用同一个包。`next` 是控制面：每次用户动作后先调它，按返回的 `next_tool` / `next_command` 继续。

## 协作模式

模式只改变谁确认中间产物，不改变什么必须成立。

| 模式 | 选题与大纲 | 成稿 | 适合 |
| --- | --- | --- | --- |
| `copilot`（默认） | 你选选题、确认大纲 | 你批准 | 新题材、敏感主张，或你想亲自把关的内容 |
| `delegated` | 宿主按你交代的目标确认这两步 | 你批准 | 常规文章，只在最终结果上需要你 |
| `managed` | 同 `delegated` | 你批准 | 持续内容工作；`watch run` 告诉你哪个项目到期 |

```bash
folovo mode <project> delegated
folovo watch create <project> --interval-hours 24 --by <你的名字>
folovo watch status
folovo watch run
```

`watch run` 是宿主显式执行的一步：只报告到期项目和下一步，不生成内容、不安装后台守护进程，也不在后台运行。证据门、平台硬约束、数字核查和成稿批准在三种模式下完全相同。

## 快速开始

要求 Python 3.9+。核心运行时只用标准库。

```bash
git clone https://github.com/roy-tong/Folovo.git
cd Folovo

# 1. 从任意输入建项目
python3 -m folovo.cli start "人形机器人开始量产，2026 年是不是商业化拐点？" --project humanoid

# 2. 问下一步
python3 -m folovo.cli next humanoid --json
```

一条典型链路：

```bash
python3 -m folovo.cli answer humanoid q_platform --value wechat
python3 -m folovo.cli task-card humanoid
python3 -m folovo.cli confirm-task humanoid

python3 -m folovo.cli research humanoid --preview
python3 -m folovo.cli search-plan humanoid
# 宿主 agent 用自己的搜索工具找 URL，然后：
python3 -m folovo.cli add-sources humanoid --url "https://..." --url "https://..."

python3 -m folovo.cli topics humanoid --count 5
python3 -m folovo.cli select-topic humanoid T1
python3 -m folovo.cli outline humanoid
python3 -m folovo.cli confirm-outline humanoid O1

python3 -m folovo.cli draft humanoid --platform wechat
python3 -m folovo.cli review humanoid D1
python3 -m folovo.cli approve humanoid D1
python3 -m folovo.cli export-draft humanoid D1 --platform wechat --format both

# 可选：从已批准稿生成静态演示稿（需要 My Taste）
python3 -m folovo.cli deck humanoid D1 --theme executive-editorial
```

从 PyPI 安装：

```bash
<!--OVO:folovo-preview-->pipx install folovo==1.6.6
folovo --version<!--/OVO:folovo-preview-->
```

或从源码安装 CLI 和 MCP：

```bash
python3 -m pip install -e ".[extract,dedupe,zh]"
folovo --version
folovo-mcp
```

可选 extra 提供正文抽取、模糊去重、中文分词和 HTML 渲染。不装也能跑核心流程。

## 一次真实运行

来自 2026-11-30 的内部端到端运行（不是客户案例）：

- 输入：「人形机器人开始量产，2026 年是不是商业化拐点？」
- 7 条证据、13 条事实、4 个选题。
- 选中的角度：量产是事实，商业化仍在验证。
- 质量门：`PASS_WITH_GAP`，列出缺失的一手来源和未支撑的数字。
- 产出：2453 字公众号稿 + HTML，附证据附录。

同一次运行也暴露了真实问题：缺少证据门、搜索查询是整句、数字只比 300 字摘要。这些问题在 v0.7.0 修复并有测试覆盖。[验收报告](docs/02-真实任务验收-20261130.md)写清了哪些已验证、哪些没有。

## 本地优先

- 内容项目在 `~/.folovo/projects/<id>/`，SQLite 历史在 `~/.folovo/`。
- 没有定时任务、守护进程或后台监听。每次 sweep、watch run 和内容步骤都由你或宿主显式发起；`watch run` 只报告到期项目。
- 默认不上传远程遥测。能力与交付事件先记录在本地 `~/.folovo`；只有本地同意策略允许时才经共享 `ovo_telemetry` 适配器上传，`DO_NOT_TRACK` / `OVO_TELEMETRY=off` 仍然优先。账号级 feed URL 和 API key 只留在本地配置或环境变量。
- 空结果也是结果。Folovo 报告信源缺口，不凭记忆补数据。

## 状态与边界

Folovo 是 **early preview**，也是 OVO Lab 的专业信息与内容运营方向，仍在本地孵化。

- v0.8.0 把产品从 Topicovo 更名为 Folovo。内部真实任务和多源 research-to-publish 交付是在 v0.6–v0.7 上验证的；改名不改变行为。
- v0.9.0 增加可选的 deck 输出：已批准稿变成五页 deck brief，再由 My Taste 渲染成静态 HTML。保留证据编号和缺口，并明确标为结构草稿；暂不产出 PPTX 或报告。My Taste 未安装时，Folovo 只写 brief 并明确报告缺渲染器，不假装生成了演示稿。
- v0.11.1 支持纯润色在无 O1 大纲时从用户原文生成，并让 Newsletter 回退保留各节正文。完整文章的证据与大纲门禁不变。
- v0.11.0 支持材料充分时直接调用所需能力、CLI/MCP 宿主上下文与语义提交、下游选择性失效、公共最终策略和真实解析/采集，以及自由创意 HTML。润色按原文核查数字，不套研究或文章最小长度门。合成跨宿主与视觉夹具通过，不宣称客户验收。
- v0.10.0 增加意图路由（润色 / 观点 / 热点 / 深度文章 / 报告 / BP）、任务级宿主上下文与宿主提交记录、`next_tool` 之外的推荐动作与可选能力，以及共享知识桥和能力使用记录。Deck 导出优先使用已批准的平台变体并记录渲染器身份；小红书改用 profile 上限 900 字，不再硬编码 700。
- 当前输出是文章、平台稿，以及可选的静态 HTML 演示稿。多版式导出支持可编辑 PPTX 文字稿。
- 三个真实选题是在 v0.6.0 上跑的；v0.7.0–v0.7.1 增加了证据门和质量修复。
- **v0.8.0 起由 Topicovo 更名而来。** 已有 `~/.topicovo` 请迁移到 `~/.folovo`，`TOPICOVO_*` 环境变量改为 `FOLOVO_*`。
- Skill 和 MCP 两个表面较新，CLI 走得最久。
- AIHOT 条款：个人研究和内部使用免费；对外商业产品、客户交付、研究报告、数据库、插件和 RAG 服务需要 AIHOT 书面授权。Folovo 保留署名和原文链接，不抓取付费墙后的全文。

如果你需要的是一个带验收记录的托管内容服务，Folovo 还没到。如果你想要一条在自己 agent 里运行、证据优先的内容生产线，它可以开始用了。

## 参与

欢迎 issue 和边界清晰的 PR。提交前读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题走 [SECURITY.md](SECURITY.md)，不要开公开 issue。

## 许可

MIT，见 [LICENSE](LICENSE)。
