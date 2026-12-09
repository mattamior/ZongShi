#!/usr/bin/env python3
"""Rebuild `data/target/watch/deleted-summary.md` from the recovered manifests.

The summary is derived data: every row comes from `<account>/recovered/manifest.json`
and the live totals from `<account>/state.json`, so it is regenerated after a recovery
run instead of being edited by hand (hand edits drifted from the archive twice).

Usage:
    python3 scripts/build_deleted_summary.py
    python3 scripts/build_deleted_summary.py --root /tmp/watch --out /tmp/s.md
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "data/target/watch"
MAX_TEXT = 46


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def short(text: object, limit: int = MAX_TEXT) -> str:
    flat = " ".join(str(text or "").split()).replace("|", "\\|")
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def media_label(items: list) -> str:
    kinds = set()
    for item in items:
        if item.get("status") == "skipped" or not item.get("file"):
            continue
        if item.get("type") == "video":
            kinds.add("video")
        elif item.get("note"):
            kinds.add("poster")
        else:
            kinds.add("photo")
    order = [kind for kind in ("video", "photo", "poster") if kind in kinds]
    return " + ".join(order) or "—"


def account_section(slug: str, handle: str, root: Path) -> list:
    manifest = read_json(root / slug / "recovered" / "manifest.json")
    state = read_json(root / slug / "state.json")
    rows = manifest.get("posts") or []
    by_source = {}
    for row in rows:
        by_source[row.get("source") or "?"] = by_source.get(row.get("source") or "?", 0) + 1
    reposts = sum(1 for row in rows if row.get("repost"))
    kept = state.get("posts_known")
    detail = " / ".join(f"{name} {count}" for name, count in sorted(by_source.items()))

    lines = [
        f"## @{handle}",
        "",
        f"- 线上保留：{kept if kept is not None else '未知'} 条",
        f"- 已恢复：{len(rows)} 条（{detail or '无'}），其中转推 {reposts} 条（只存正文＋封面）",
        "",
        "| 时间 (UTC) | 文本 | 媒体 | 来源 |",
        "|---|---|---|---|",
    ]
    for row in sorted(rows, key=lambda item: item.get("created_unix") or 0):
        created = str(row.get("created_at") or "")
        stamp = created[:16].replace("T", " ") if created else "—"
        text = short(row.get("text"))
        if row.get("repost"):
            # Wayback text already starts with "RT @handle:"; keep one label only.
            body = re.sub(r"^RT @[A-Za-z0-9_]+:\s*", "", str(row.get("text") or ""))
            text = short(f"RT @{row.get('repost_of_handle') or '?'}：{body}")
        lines.append(f"| {stamp} | {text} | {media_label(row.get('media') or [])} | {row.get('source') or '?'} |")
    lines.append("")
    return lines


def build(root: Path, out: Path | None = None) -> Path:
    """Write the summary for one watch root and return the file it wrote."""
    accounts = read_json(root / "accounts.json").get("accounts") or []
    if not accounts:
        raise SystemExit(f"no accounts in {root / 'accounts.json'}")

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    lines = [
        "# 被删帖恢复记录（" + " / ".join("@" + str(a["handle"]) for a in accounts) + "）",
        "",
        f"生成时间：{now} UTC（`python3 scripts/build_deleted_summary.py` 重建，勿手工编辑）",
        "",
        "两个账号都删掉了大量帖子。下表是从第三方镜像补回的已删帖，恢复记录与线上抓取分开存放"
        "（`recovered/`），「来源」标明出处，「媒体」标出本地存到了什么。",
        "",
    ]
    for account in accounts:
        lines.extend(account_section(str(account["slug"]), str(account["handle"]), root))
    lines.extend([
        "## 覆盖边界",
        "",
        "- x-sou 只覆盖它爬过的时间段；Wayback 只有被存档过的状态页，且 archive.org 对本机限流，"
        "剩余快照按小时慢慢补。",
        "- 抓取之前就被删、又没被任何镜像爬到的帖子无法恢复；已删视频若 CDN 返回 403，只能保留封面帧。",
        "- 转推照常入库但不下载视频（只留正文和封面）；线上抓取仍不计转推。",
        "- 明细：`<账号>/recovered/index.csv`、`manifest.json`；Wayback 原始 JSON 快照在 `recovered/raw/`。",
        "",
    ])
    target = out or root / "deleted-summary.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="watch root holding one dir per account")
    parser.add_argument("--out", type=Path, default=None, help="output path (default <root>/deleted-summary.md)")
    args = parser.parse_args()
    target = build(args.root, args.out)
    print(f"wrote {target}")


if __name__ == "__main__":
    main()