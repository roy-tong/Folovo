# Folovo 单篇操作卡

> 每期 1 主 + 2 子，每篇一个项目。平台固定 `wechat`。默认 `delegated`，敏感题用 `copilot`。
> 快评用 `--intent news`，深度用 `--intent article`；不填时按种子识别，事件默认走深度文章。
> 成稿批准必须由具名本人在交互式终端完成，不能由 agent 代批。

## 0. 一期三项目

主条、子条各建一个项目，共用同一批来源：

| 位置 | 项目名 | 意图 | 复用方式 |
| --- | --- | --- | --- |
| 主条 | `ai-YYYYMMDD-main` | `news` 或 `article` | 先跑研究，形成主证据账本 |
| 子条 1 | `ai-YYYYMMDD-sub1` | `take` | 把主条证据里的 URL 用 `add-sources` 加进来 |
| 子条 2 | `ai-YYYYMMDD-sub2` | `article` | 同上；产品事实只引产品 README、`docs/feature-status.md` 或公开文档 |

子条不重新发明事实。主条核过的数字，子条引用同一来源。

## 1. 建项目

```bash
cd "/Users/roytong/Documents/ai/01-商业项目/ovo family/Folovo"

python3 -m folovo.cli start "融资近 5 亿的机器人公司倒闭，机器人离普通家庭还有多远" \
  --project ai-20261216-main --intent news
python3 -m folovo.cli next ai-20261216-main --json
```

## 2. 补齐已知信息（不要重复问读者/平台）

```bash
python3 -m folovo.cli answer ai-20261216-main q_platform --value wechat
python3 -m folovo.cli answer ai-20261216-main q_audience --value "非技术大众：22-40 岁城市职场人、学生、自由职业者"
python3 -m folovo.cli answer ai-20261216-main q_goal --value "科普 + 热点解读，提升阅读与转发"
python3 -m folovo.cli task-card ai-20261216-main
python3 -m folovo.cli confirm-task ai-20261216-main
```

## 3. 研究：证据门

```bash
python3 -m folovo.cli research ai-20261216-main --preview --sources radar,aihot
python3 -m folovo.cli search-plan ai-20261216-main
# 用宿主 WebSearch / FetchURL 按计划找 URL，优先一手来源
python3 -m folovo.cli add-sources ai-20261216-main --url "https://..." --url "https://..."
# 公司/产品/事件题材，官网或公告加 --kind official
python3 -m folovo.cli coverage ai-20261216-main
```

证据门按意图分档：热点快评 2 条外部 / 1 个独立来源；深度文章 4 条 / 3 个；调研报告 8 条 / 5 个。公司/产品/事件需一手来源。
不够时：

- 先补来源；
- 只有在你明确决定「先发快评」时，才用 `accept-gap --note "..."`，缺口会留在 coverage 和 review 里。

## 4. 选题与大纲

```bash
python3 -m folovo.cli topics ai-20261216-main --count 5
python3 -m folovo.cli select-topic ai-20261216-main T1
python3 -m folovo.cli outline ai-20261216-main --sections 4
python3 -m folovo.cli confirm-outline ai-20261216-main O1
```

## 5. 成稿与审查

```bash
python3 -m folovo.cli draft ai-20261216-main --platform wechat
python3 -m folovo.cli review ai-20261216-main D1
```

审查要点：引用完整性、无依据数字、来源多样性、平台长度、标题党风险。
审查不通过不能批准；有缺口时，缺口要在审查记录里看得见。

## 6. 人工批准与导出

```bash
python3 -m folovo.cli approve ai-20261216-main D1 --actor <你的名字>
python3 -m folovo.cli export-draft ai-20261216-main D1 --format editions --targets wechat
```

导出后：

- `wechat.html` 粘进公众号编辑器；
- 在编辑器里检查链接、图片、脚注；
- 手动补首图、摘要、AI 声明；
- 发布后把数据回填到 `templates/04-排期与复盘.csv`。

## 7. 每周节奏

```bash
python3 -m folovo.cli mode ai-20261216-main delegated
python3 -m folovo.cli watch create ai-20261216-main --interval-hours 168 --by <你的名字>
python3 -m folovo.cli watch run
```

`watch run` 只报告到期项目，不生成内容、不自动发布。

## 8. 每日扫描

```bash
cd "/Users/roytong/Documents/ai/01-商业项目/ovo family/讯智算公众号"
bash scripts/daily_scan.sh
```

输出：`data/processed/ai_hotlist.md`、`signal_digest.md`、`topic_scorecard.md`。
