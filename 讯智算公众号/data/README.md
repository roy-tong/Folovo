# 数据说明

## 这次抓了什么

| 文件 | 内容 | 时点 | 来源 |
| --- | --- | --- | --- |
| `raw/wechat_24h.json` | 微信 24h 热文榜 | 2026-12-12 | 今日热榜 `tophub.today/n/WnBe01o371` |
| `raw/wechat_24h_pages.json` | 微信 24h 热文榜去重样本（32 条） | 2026-12-12 | 同上 |
| `raw/{weibo,zhihu,baidu,douyin,toutiao}.json` | 大众平台热榜 | 2026-12-12 | 今日热榜对应节点 |
| `raw/{36kr,huxiu,qbitai,jiqizhixin,ithome,readhub,...}.json` | 商业与 AI 垂类热榜 | 2026-12-12 | 今日热榜对应节点 |
| `signal.db` + `signal/` | Folovo signal 采集的 13 组关键词结果 | 2026-12-12 | AIHOT、AI News Radar、RSS、Hacker News、AIHOT 日报 |
| `processed/ai_hotlist.{json,md}` | 热榜中的 AI 条目、跨平台同题、各平台 AI 占比 | 由脚本生成 | 上述快照 |
| `processed/signal_digest.{json,md}` | 去重后的 AI 信号、主题分布、多关键词命中 | 由脚本生成 | `signal.db` |
| `processed/topic_scorecard.md` | 15 个事件的选题打分与标题候选 | 由脚本生成 | 热榜 + 信号 |
| `processed/title_patterns.md` | 三类标题的长度/数字/标点统计 | 由脚本生成 | 热榜快照 |

## 怎么复跑

```bash
bash scripts/daily_scan.sh
```

单跑某一步：

```bash
python3 scripts/fetch_hotlists.py --out data/raw
python3 scripts/fetch_wechat_pages.py --pages 1 --out data/raw
python3 scripts/build_signal_digest.py
python3 scripts/analyze_hotlists.py
python3 scripts/score_topics.py
python3 scripts/title_stats.py
```

## 边界

- 这些是**公开页面快照**，不是微信后台数据。榜单排名、热度值不等于阅读量、涨粉或推荐量。
- 微信「10.0万」是展示上限，真实阅读可能更高；样本只有 32 条，不能代表全平台。
- 热榜随时变化，快照只对抓取时刻负责。做选题前至少再看一次实时榜。
- 今日热榜是聚合页，榜单条目可能重复或延迟；同一事件以原始链接为准。
- AIHOT 条款：个人研究和内部使用免费；对外商业产品、客户交付、研究报告、数据库、插件和 RAG 服务需书面授权。本目录用于内部选题与内容生产，不对外转售数据。
- 不抓取付费墙后全文；不把媒体标题当事实，成稿前用 Folovo 证据门回到原始来源。

## 本次运行修复的一个阻塞问题

Folovo v0.21.0 的 `research` 命令在收尾写遥测时引用了未导入的 `projects`，任何 `research` 调用都会报 `NameError`。已在 `Folovo/folovo/research.py` 补上 `from . import projects`，并跑完 292 个测试（14 个跳过，全部通过）。主工作树还有其他未提交改动，这次只改了这一行导入。
