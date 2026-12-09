#!/usr/bin/env python3
"""Summarise a captured FxTwitter account into stats.json for reporting.

Counts live originals (plus a self-repost that replaced its original in the
timeline), then reports cadence, totals, per-year medians, media mix, hour and
weekday performance. Deleted posts recovered from an archive are counted but
excluded from engagement medians because their metrics are gone.

Usage:
    python3 scripts/analyze_account.py --capture data/target/suikakoori
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import statistics as stats
from pathlib import Path

CST = dt.timezone(dt.timedelta(hours=8))


def load_posts(capture: Path) -> list[dict]:
    rows = [json.loads(line) for line in (capture / "originals.jsonl").open(encoding="utf-8")]
    seen = {row["id"] for row in rows}
    for line in (capture / "reposts.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        if row["id"] not in seen:
            rows.append(row)
            seen.add(row["id"])
    for row in rows:
        row["ts"] = int(row["created_timestamp"])
    rows.sort(key=lambda row: row["ts"])
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, default=Path("data/target/suikakoori"))
    args = parser.parse_args()

    rows = load_posts(args.capture)
    collection = json.loads((args.capture / "collection.json").read_text(encoding="utf-8"))
    archive = json.loads((args.capture / "archive.json").read_text(encoding="utf-8"))
    utc = lambda value: dt.datetime.fromtimestamp(value, dt.timezone.utc)

    view_values = [row["views"] for row in rows]
    like_values = [row["likes"] for row in rows]
    gaps = [(rows[i + 1]["ts"] - rows[i]["ts"]) / 86400 for i in range(len(rows) - 1)]
    span_days = (rows[-1]["ts"] - rows[0]["ts"]) / 86400

    def group(key_fn) -> dict:
        groups: dict[str, list[dict]] = collections.defaultdict(list)
        for row in rows:
            groups[str(key_fn(row))].append(row)
        return {
            key: {
                "n": len(group),
                "views_median": int(stats.median(r["views"] for r in group)),
                "likes_median": int(stats.median(r["likes"] for r in group)),
            }
            for key, group in sorted(groups.items(), key=lambda kv: -len(kv[1]))
        }

    payload = {
        "profile": collection["account"],
        "coverage": {
            "live_posts": len(rows),
            "reported_statuses": collection["account"].get("reported_status_count_at_capture"),
            "deleted_recovered": archive["post_count"] - len({row["id"] for row in rows} & {p["id"] for p in archive["posts"]}),
            "archive_posts": archive["post_count"],
            "first_post": utc(rows[0]["ts"]).isoformat(),
            "last_post": utc(rows[-1]["ts"]).isoformat(),
            "span_days": round(span_days, 1),
            "termination_reason": collection["collection"].get("termination_reason"),
            "api_cursor_exhausted": collection["collection"].get("api_cursor_exhausted"),
        },
        "cadence": {
            "posts_per_week": round(len(rows) / (span_days / 7), 2),
            "gap_median_days": round(stats.median(gaps), 1),
            "gap_mean_days": round(stats.mean(gaps), 1),
            "gap_max_days": round(max(gaps), 1),
            "by_year": dict(collections.Counter(utc(row["ts"]).year for row in rows)),
        },
        "engagement": {
            "sum_views": sum(view_values),
            "sum_likes": sum(like_values),
            "sum_reposts": sum(row["reposts"] for row in rows),
            "sum_bookmarks": sum(row["bookmarks"] for row in rows),
            "sum_quotes": sum(int(row.get("quotes") or 0) for row in rows),
            "views_median": int(stats.median(view_values)),
            "likes_median": int(stats.median(like_values)),
            "views_max": max(view_values),
            "likes_max": max(like_values),
            "like_rate_median_pct": round(stats.median(r["likes"] / r["views"] for r in rows) * 100, 2),
            "bookmark_rate_median_pct": round(stats.median(r["bookmarks"] / r["views"] for r in rows) * 100, 2),
            "repost_rate_median_pct": round(stats.median(r["reposts"] / r["views"] for r in rows) * 100, 2),
        },
        "by_year": {
            year: {
                "n": len(group),
                "views_median": int(stats.median(r["views"] for r in group)),
                "likes_median": int(stats.median(r["likes"] for r in group)),
                "like_rate_median_pct": round(stats.median(r["likes"] / r["views"] for r in group) * 100, 2),
            }
            for year, group in (
                (year, [row for row in rows if utc(row["ts"]).year == year]) for year in (2024, 2025, 2026)
            )
        },
        "by_media_type": group(lambda row: row["media"]["all"][0]["type"]),
        "by_hour_cst": group(lambda row: f"{utc(row['ts']).astimezone(CST).hour // 3 * 3:02d}"),
        "by_weekday_cst": group(lambda row: utc(row["ts"]).astimezone(CST).strftime("%a")),
        "top_views": [
            {"id": row["id"], "date": utc(row["ts"]).date().isoformat(), "views": row["views"],
             "likes": row["likes"], "reposts": row["reposts"]}
            for row in sorted(rows, key=lambda row: -row["views"])[:5]
        ],
        "top_likes": [
            {"id": row["id"], "date": utc(row["ts"]).date().isoformat(), "views": row["views"],
             "likes": row["likes"]}
            for row in sorted(rows, key=lambda row: -row["likes"])[:5]
        ],
    }
    (args.capture / "stats.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(payload["engagement"], ensure_ascii=False, indent=1))
    print(json.dumps(payload["by_year"], ensure_ascii=False, indent=1))
    print(f"wrote {args.capture / 'stats.json'}")


if __name__ == "__main__":
    main()
