#!/usr/bin/env python3
"""抓取今日热榜（tophub.today）公开榜单，输出结构化 JSON。

只读公开页面，不登录、不绕验证、不高频请求。每次运行约 20 个请求。
用法：python3 scripts/fetch_hotlists.py [--out data/raw]
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

NODES = {
    "wechat_24h": ("WnBe01o371", "微信24h热文榜"),
    "weibo": ("KqndgxeLl9", "微博热搜榜"),
    "zhihu": ("mproPpoq6O", "知乎热榜"),
    "baidu": ("Jb0vmloB1G", "百度实时热点"),
    "douyin": ("DpQvNABoNE", "抖音总榜"),
    "toutiao": ("x9ozB4KoXb", "今日头条热榜"),
    "36kr": ("Q1Vd5Ko85R", "36氪24小时热榜"),
    "huxiu": ("5VaobgvAj1", "虎嗅网热文"),
    "jiqizhixin": ("DOvnNz1vEB", "机器之心"),
    "qbitai": ("MZd7azPorO", "量子位"),
    "ithome": ("74Kvx59dkx", "IT之家"),
    "guokr": ("20MdK2vw1q", "果壳科学人"),
    "readhub": ("b0vmrPldB1", "Readhub"),
    "zhihu_daily": ("KMZd7VOvrO", "知乎日报"),
    "tencent_news": ("12owgX0oNV", "腾讯新闻"),
    "yicai": ("0MdKam4ow1", "第一财经"),
    "juejin": ("rYqoXz8dOD", "掘金"),
    "woshipm": ("20MdKx4ew1", "人人都是产品经理"),
    "jike": ("m4ejZz1exE", "即刻圈子"),
    "producthunt": ("LBwdG0jePx", "Product Hunt"),
    "github": ("rYqoXQ8vOD", "GitHub"),
}

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
ROW_RE = re.compile(r"<tr>(.*?)</tr>", re.S)
LINK_RE = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
HEAT_RE = re.compile(r'<td class="ws"[^>]*>(.*?)</td>', re.S)
TAG_RE = re.compile(r"<[^>]+>")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub("", text)).strip()


def fetch(node_id: str) -> str:
    url = f"https://tophub.today/n/{node_id}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="ignore")


JUNK = ("' + ", "+ v.title", "+ item.title", "item.title", "v.title", "extra +")


def parse(html: str) -> list:
    items, seen = [], set()
    for row in ROW_RE.findall(html):
        heat_m = HEAT_RE.search(row)
        link_m = LINK_RE.search(row)
        if not link_m:
            continue
        url, raw_title = link_m.group(1), link_m.group(2)
        title = clean(raw_title)
        if not title or len(title) < 2 or title in seen:
            continue
        if any(j in title for j in JUNK):
            continue
        seen.add(title)
        heat = clean(heat_m.group(1)) if heat_m else ""
        items.append({"rank": len(items) + 1, "title": title, "url": url, "heat": heat})
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    tz = timezone(timedelta(hours=8))
    fetched_at = datetime.now(tz).isoformat(timespec="seconds")

    for key, (node_id, name) in NODES.items():
        try:
            html = fetch(node_id)
            items = parse(html)
            payload = {
                "node": node_id,
                "name": name,
                "source": f"https://tophub.today/n/{node_id}",
                "fetched_at": fetched_at,
                "count": len(items),
                "items": items,
            }
            path = out_dir / f"{key}.json"
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{key:14s} {len(items):3d} 条  {name}")
        except Exception as exc:  # 单源失败不影响整轮
            print(f"{key:14s} ERROR  {exc}")
        time.sleep(1.2)

    index = {
        "fetched_at": fetched_at,
        "source": "https://tophub.today",
        "nodes": {k: {"node": v[0], "name": v[1], "file": f"{k}.json"} for k, v in NODES.items()},
        "note": "公开榜单快照；排名与热度为抓取时刻值，不代表微信后台数据。",
    }
    (out_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
