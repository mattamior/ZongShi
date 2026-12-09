#!/usr/bin/env python3
"""Merge per-post visual labels with capture metrics into one analysis table.

Inputs:
  data/target/<name>/originals.jsonl        live posts (FxTwitter rows)
  data/target/<name>/visual/batch-*.json    visual labels keyed by post id
  data/target/<name>/archive.json           xgather index (deleted posts)

Output: data/target/<name>/posts-analysis.jsonl  +  a printed summary.
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics as stats
from pathlib import Path

CAPTURE = Path("data/target/suikakoori")
LABELS = CAPTURE


def load_rows(capture: Path) -> list[dict]:
    rows = [json.loads(line) for line in (capture / "originals.jsonl").open(encoding="utf-8")]
    for row in rows:
        row["state"] = "live"
    # A self-repost of a still-live status replaces that status in the timeline feed,
    # so it never shows up in originals.jsonl. Treat it as a live post.
    for line in (capture / "reposts.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        # Keep self-reposts (author == reposter) as own posts; a retweet of someone
        # else's post is not the account's content and must not enter the table.
        author = (row.get("author") or {}).get("id")
        reposter = (row.get("reposted_by") or {}).get("id")
        if str(author) != str(reposter):
            continue
        if not any(existing["id"] == row["id"] for existing in rows):
            row["state"] = "live"
            rows.append(row)
    return rows


def load_labels(labels_dir: Path) -> dict[str, dict]:
    labels: dict[str, dict] = {}
    for path in sorted((labels_dir / "visual").glob("batch-*.json")):
        for item in json.loads(path.read_text(encoding="utf-8")):
            labels[item["id"]] = item
    return labels


def median(values: list[float]) -> float:
    return stats.median(values) if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, default=CAPTURE, help="snapshot with originals.jsonl/reposts.jsonl")
    parser.add_argument("--labels", type=Path, default=LABELS, help="dir holding visual/batch-*.json")
    parser.add_argument("--archive", type=Path, default=None, help="dir holding archive.json + deleted-index.json")
    args = parser.parse_args()
    capture = args.capture
    archive_dir = args.archive or args.labels
    rows = load_rows(capture)
    labels = load_labels(args.labels)
    archive = json.loads((archive_dir / "archive.json").read_text(encoding="utf-8"))
    deleted_index = json.loads((archive_dir / "deleted-index.json").read_text(encoding="utf-8"))
    deleted_dates = {item["id"]: item["datetime"] for item in deleted_index}

    merged = []
    for row in rows:
        label = labels.get(row["id"], {})
        merged.append({
            "id": row["id"],
            "created_at": row["created_at"],
            "created_timestamp": int(row["created_timestamp"]),
            "state": "live",
            "media_type": row["media"]["all"][0]["type"],
            "media_count": len(row["media"]["all"]),
            "width": row["media"]["all"][0].get("width"),
            "height": row["media"]["all"][0].get("height"),
            "duration": row["media"]["all"][0].get("duration"),
            "views": int(row.get("views") or 0),
            "likes": int(row.get("likes") or 0),
            "reposts": int(row.get("reposts") or 0),
            "bookmarks": int(row.get("bookmarks") or 0),
            "quotes": int(row.get("quotes") or 0),
            "url": f"https://x.com/suikakoori/status/{row['id']}",
            **{k: label.get(k) for k in (
                "desc", "set_size", "framing", "setting", "wardrobe", "hair", "makeup",
                "pose", "gaze", "light", "color", "mood", "ai_generated", "ai_confidence",
                "ai_evidence", "hook", "stage", "props", "text_in_image")},
        })

    live_ids = {row["id"] for row in rows}
    for item in deleted_index:
        if item["id"] in live_ids:
            continue
        label = labels.get(item["id"], {})
        merged.append({
            "id": item["id"],
            "created_at": item["datetime"],
            "created_timestamp": None,
            "state": "deleted",
            "media_type": "video" if any(f.endswith(".mp4") for f in item["files"]) else "photo",
            "media_count": len([f for f in item["files"] if f.endswith(".jpg") and "_f" not in f and "poster" not in f]) or 1,
            "views": None, "likes": None, "reposts": None, "bookmarks": None, "quotes": None,
            "url": f"https://x.com/suikakoori/status/{item['id']}",
            **{k: label.get(k) for k in (
                "desc", "set_size", "framing", "setting", "wardrobe", "hair", "makeup",
                "pose", "gaze", "light", "color", "mood", "ai_generated", "ai_confidence",
                "ai_evidence", "hook", "stage", "props", "text_in_image")},
        })

    merged.sort(key=lambda r: r["created_at"] or "")
    with (capture / "posts-analysis.jsonl").open("w", encoding="utf-8") as stream:
        for row in merged:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    missing = [r["id"] for r in merged if not r.get("desc")]
    print(f"merged {len(merged)} posts ({sum(1 for r in merged if r['state']=='live')} live / "
          f"{sum(1 for r in merged if r['state']=='deleted')} deleted); unlabeled: {missing}")

    live = [r for r in merged if r["state"] == "live"]
    for field in ("ai_generated", "setting", "wardrobe", "mood", "framing", "gaze", "light", "color", "makeup", "stage"):
        counts = collections.Counter(r.get(field) for r in live)
        print(f"{field}: {dict(counts.most_common())}")
    ai_high = sum(1 for r in live if r.get("ai_generated") == "ai" and r.get("ai_confidence") == "high")
    ai_any = sum(1 for r in live if r.get("ai_generated") == "ai")
    print(f"ai flagged: {ai_any}/{len(live)} (high confidence {ai_high})")

    # performance by label
    for field in ("wardrobe", "setting", "mood", "ai_generated"):
        groups: dict[str, list[dict]] = collections.defaultdict(list)
        for row in live:
            groups[str(row.get(field))].append(row)
        print(f"\nviews/likes by {field}:")
        for key, group in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            views = [r["views"] for r in group]
            likes = [r["likes"] for r in group]
            print(f"  {key:>14} n={len(group):<3} median views={int(median(views)):<8} median likes={int(median(likes))}")


if __name__ == "__main__":
    main()
