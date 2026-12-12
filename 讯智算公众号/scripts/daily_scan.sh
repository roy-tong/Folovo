#!/usr/bin/env bash
# 公众号 AI 运营：每日扫榜 + 信号采集 + 选题打分
# 用法：bash scripts/daily_scan.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FOLOVO="/Users/roytong/Documents/ai/01-商业项目/ovo family/Folovo"

cd "$ROOT"
echo "== 1/4 跨平台热榜 =="
python3 scripts/fetch_hotlists.py --out data/raw
python3 scripts/fetch_wechat_pages.py --pages 1 --out data/raw

echo "== 2/4 Folovo 信号采集（近 3 天）=="
cd "$FOLOVO"
for kw in "AI" "大模型" "智能体" "具身智能" "AI视频"; do
  echo "-- $kw"
  python3 -m folovo.cli signal sweep "$kw" --days 3 --limit 30 \
    --sources aihot,reports,radar,rss,hn \
    --db "$ROOT/data/signal.db" --out "$ROOT/data/signal" | head -3
done

echo "== 3/4 汇总 =="
cd "$ROOT"
python3 scripts/build_signal_digest.py
python3 scripts/analyze_hotlists.py

echo "== 4/4 选题打分 =="
python3 scripts/score_topics.py

echo
echo "完成。先看："
echo "  data/processed/topic_scorecard.md"
echo "  data/processed/ai_hotlist.md"
echo "  data/processed/signal_digest.md"
