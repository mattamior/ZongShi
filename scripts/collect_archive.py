#!/usr/bin/env python3
"""Index an account's posts from the public xgather (mes-y.com) archive pages.

xgather keeps posts that were later deleted from X, so it complements the
FxTwitter timeline capture: post ids, dates, and media URLs can be recovered
for statuses that now return 404. The listing is HTML; this parses the
`/tweets/<id>` links with their date and pbs media URLs.

Usage:
    python3 scripts/collect_archive.py --handle suikakoori --output data/target/suikakoori/archive.json
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = "https://mes-y.com/creators/{handle}"
UA = "Mozilla/5.0 (compatible; zongshi-research/1.0)"
ENTRY = re.compile(r"/tweets/(\d{15,25})")
MEDIA = re.compile(r"https://pbs\.twimg\.com/(?:media|amplify_video_thumb)/([A-Za-z0-9_\-]+)")
DATE = re.compile(r"·\s*(\d{4}-\d{2}-\d{2})")


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", "replace")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handle", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-pages", type=int, default=20)
    args = parser.parse_args()

    start = BASE.format(handle=args.handle)
    cursor = None
    seen_cursors = set()
    posts: dict[str, dict] = {}
    order: list[str] = []
    for page in range(args.max_pages):
        url = start if not cursor else f"{start}?cursor={cursor}"
        html = fetch(url)
        # split per tweet card, keep id + date + media between this and the next card
        matches = list(ENTRY.finditer(html))
        for index, match in enumerate(matches):
            post_id = match.group(1)
            end = matches[index + 1].start() if index + 1 < len(matches) else len(html)
            chunk = html[match.end():end]
            date_match = DATE.search(chunk)
            media = MEDIA.findall(chunk)
            if post_id not in posts:
                order.append(post_id)
                posts[post_id] = {
                    "id": post_id,
                    "archived_date": date_match.group(1) if date_match else None,
                    "media": list(dict.fromkeys(media)),
                }
            else:
                existing = posts[post_id]["media"]
                posts[post_id]["media"] = list(dict.fromkeys(existing + media))
        next_cursor = None
        for found in re.finditer(r"cursor=([A-Za-z0-9_\-]+)", html):
            if found.group(1) != cursor and found.group(1) not in seen_cursors:
                next_cursor = found.group(1)
        print(f"page {page + 1}: {len(posts)} posts total", flush=True)
        if not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        time.sleep(1.0)

    payload = {
        "handle": args.handle,
        "source": "mes-y.com (xgather public listing)",
        "note": "Archive includes posts later deleted from X; media URLs may still resolve after deletion.",
        "post_count": len(posts),
        "posts": [posts[post_id] for post_id in order],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.output} ({len(posts)} posts)")


if __name__ == "__main__":
    main()
