#!/usr/bin/env python3
"""抓取微信 24h 热文榜多页，扩大 10 万+ 标题样本。

用法：python3 scripts/fetch_wechat_pages.py [--pages 5] [--out data/raw]
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=5)
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()
    tz = timezone(timedelta(hours=8))
    fetched_at = datetime.now(tz).isoformat(timespec="seconds")
    seen, items = set(), []
    for page in range(1, args.pages + 1):
        url = f"https://tophub.today/n/WnBe01o371?page={page}"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"page {page} ERROR {exc}")
            continue
        added = 0
        for row in ROW_RE.findall(html):
            link_m = LINK_RE.search(row)
            if not link_m:
                continue
            href, raw_title = link_m.group(1), link_m.group(2)
            title = clean(raw_title)
            if not title or title in seen:
                continue
            seen.add(title)
            heat_m = HEAT_RE.search(row)
            items.append(
                {
                    "title": title,
                    "url": href,
                    "heat": clean(heat_m.group(1)) if heat_m else "",
                    "page": page,
                }
            )
            added += 1
        print(f"page {page}: +{added}")
        time.sleep(1.2)

    payload = {
        "source": "https://tophub.today/n/WnBe01o371",
        "fetched_at": fetched_at,
        "count": len(items),
        "items": items,
    }
    path = Path(args.out) / "wechat_24h_pages.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"合计 {len(items)} 条 -> {path}")


if __name__ == "__main__":
    main()
