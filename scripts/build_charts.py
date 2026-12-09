#!/usr/bin/env python3
"""Render the analysis charts for the @suikakoori report as PNG files.

Reads data/target/suikakoori/posts-analysis.jsonl and writes
docs/<report-dir>/charts/*.png. Chart styling follows site/style.css tokens.

Usage:
    python3 scripts/build_charts.py --out docs/suikakoori-20261204/charts
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import statistics as stats
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK = (15, 23, 42)
LABELS = {
    "casual": "日常便装", "dress": "连衣裙", "skirt_set": "短裙套装", "cosplay": "角色扮演",
    "leather": "皮衣", "sportswear": "运动装", "school_uniform": "制服", "other": "其他",
    "unknown": "未标注", "swimwear": "泳装", "lingerie": "内衣风", "kimono": "和风",
    "maid": "女仆装", "sleepwear": "睡衣",
}
MUTED = (100, 116, 139)
GRID = (226, 232, 240)
ACCENT = (37, 99, 235)
ACCENT_SOFT = (191, 219, 254)
WARM = (234, 88, 12)
BG = (255, 255, 255)

FONT_PATH = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_BOLD = "/System/Library/Fonts/STHeiti Medium.ttc"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_PATH, size, index=0)


def dashed_line(draw: ImageDraw.ImageDraw, x0, y0, x1, y1, fill, dash=6, gap=5, width=1):
    if y0 == y1:
        x = x0
        while x < x1:
            draw.line([(x, y0), (min(x + dash, x1), y0)], fill=fill, width=width)
            x += dash + gap
    else:
        y = y0
        while y < y1:
            draw.line([(x0, y), (x0, min(y + dash, y1))], fill=fill, width=width)
            y += dash + gap


def money(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{value / 1_000:.0f}k"
    return str(value)


def timeline_chart(posts: list[dict], path: Path) -> None:
    live = [p for p in posts if p["state"] == "live" and p["views"]]
    live.sort(key=lambda p: p["created_timestamp"])
    width, height = 1600, 620
    left, right, top, bottom = 96, 48, 104, 78
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    title_font, label_font, small_font = font(30, True), font(18), font(15)
    draw.text((left, 26), "每条帖子的播放量（对数轴）", fill=INK, font=title_font)
    first = dt.datetime.fromtimestamp(live[0]["created_timestamp"], dt.timezone.utc).strftime("%Y-%m")
    last = dt.datetime.fromtimestamp(live[-1]["created_timestamp"], dt.timezone.utc).strftime("%Y-%m")
    draw.text((left, 66), f"{len(live)} 条原帖 · {first} → {last}",
              fill=MUTED, font=small_font)

    start = dt.datetime(2024, 7, 1, tzinfo=dt.timezone.utc).timestamp()
    end = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc).timestamp()
    plot_w, plot_h = width - left - right, height - top - bottom
    low, high = 3.5, 6.5  # log10 views 3k .. 3M

    def x_of(ts: float) -> float:
        return left + (ts - start) / (end - start) * plot_w

    def y_of(views: int) -> float:
        return top + plot_h - (math.log10(max(views, 3000)) - low) / (high - low) * plot_h

    # grid
    for power in range(4, 7):
        y = y_of(10 ** power)
        draw.line([(left, y), (width - right, y)], fill=GRID, width=1)
        draw.text((left - 12, y - 9), money(10 ** power), fill=MUTED, font=small_font, anchor="ra")
    for year in (2024, 2025, 2026, 2027):
        for month in (1, 7):
            ts = dt.datetime(year, month, 1, tzinfo=dt.timezone.utc).timestamp()
            if start <= ts <= end:
                x = x_of(ts)
                draw.line([(x, top), (x, top + plot_h)], fill=(241, 245, 249), width=1)
                label = f"{year}-{month:02d}" if month == 1 else f"{year}-H2"
                draw.text((x + 6, top + plot_h + 10), label, fill=MUTED, font=small_font)

    median = int(stats.median(p["views"] for p in live))
    my = y_of(median)
    dashed_line(draw, left, my, width - right, my, ACCENT, width=2)
    draw.text((left + 6, my - 24), f"中位数 {money(median)}", fill=ACCENT, font=small_font)

    palette = {2024: (148, 163, 184), 2025: (37, 99, 235), 2026: (234, 88, 12)}
    for post in live:
        year = dt.datetime.fromtimestamp(post["created_timestamp"], dt.timezone.utc).year
        x, y = x_of(post["created_timestamp"]), y_of(post["views"])
        r = 5 if post["views"] >= median else 4
        draw.ellipse([(x - r, y - r), (x + r, y + r)], fill=palette.get(year, ACCENT), outline=BG)
    for index, post in enumerate(sorted(live, key=lambda p: -p["views"])[:3]):
        x, y = x_of(post["created_timestamp"]), y_of(post["views"])
        date = dt.datetime.fromtimestamp(post["created_timestamp"], dt.timezone.utc).strftime("%Y-%m")
        offset = (-106, -30) if index == 0 else (10, -30 + 34 * index)
        draw.text((x + offset[0], y + offset[1]), f"{money(post['views'])} · {date}", fill=INK, font=small_font)

    legend_y = height - 40
    for index, (year, color) in enumerate(palette.items()):
        lx = left + index * 110
        draw.ellipse([(lx, legend_y - 5), (lx + 10, legend_y + 5)], fill=color)
        draw.text((lx + 18, legend_y - 10), str(year), fill=MUTED, font=small_font)
    image.save(path)


def hours_chart(posts: list[dict], path: Path) -> None:
    live = [p for p in posts if p["state"] == "live" and p["views"]]
    buckets: dict[int, list[int]] = collections.defaultdict(list)
    for post in live:
        cst = dt.datetime.fromtimestamp(post["created_timestamp"], dt.timezone(dt.timedelta(hours=8)))
        buckets[cst.hour].append(post["views"])
    grouped: list[tuple[str, list[int]]] = []
    for start in range(0, 24, 3):
        values = [v for hour in range(start, start + 3) for v in buckets.get(hour, [])]
        grouped.append((f"{start:02d}-{start + 2:02d}", values))

    width, height = 1200, 460
    left, right, top, bottom = 88, 32, 66, 66
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    title_font, small_font = font(28, True), font(15)
    draw.text((left, 24), "北京时间发帖时段 × 中位播放量", fill=INK, font=title_font)
    plot_w, plot_h = width - left - right, height - top - bottom
    medians = [int(stats.median(v)) if v else 0 for _, v in grouped]
    peak = max(medians)
    slot = plot_w / len(grouped)
    for index, ((label, _), value) in enumerate(zip(grouped, medians)):
        h = 0 if not value else value / peak * plot_h
        x0 = left + index * slot + 12
        x1 = left + (index + 1) * slot - 12
        draw.rectangle([(x0, top + plot_h - h), (x1, top + plot_h)], fill=ACCENT if value else GRID)
        draw.text(((x0 + x1) / 2, top + plot_h - h - 22), money(value) if value else "-",
                  fill=INK, font=small_font, anchor="ma")
        draw.text(((x0 + x1) / 2, top + plot_h + 10), label, fill=MUTED, font=small_font, anchor="ma")
        draw.text(((x0 + x1) / 2, top + plot_h + 30), f"{len(grouped[index][1])}条",
                  fill=MUTED, font=small_font, anchor="ma")
    draw.line([(left, top + plot_h), (width - right, top + plot_h)], fill=GRID, width=1)
    image.save(path)


def composition_chart(posts: list[dict], path: Path) -> None:
    live = [p for p in posts if p["state"] == "live" and p["views"]]
    counts = collections.Counter(p.get("wardrobe") or "unknown" for p in live)
    width, height = 1200, 520
    left, right, top, bottom = 150, 48, 76, 40
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    title_font, small_font = font(28, True), font(16)
    draw.text((left, 24), "服装类型分布（条数）", fill=INK, font=title_font)
    plot_w, plot_h = width - left - right, height - top - bottom
    items = counts.most_common(9)
    peak = max(counts.values())
    row_h = plot_h / len(items)
    for index, (label, value) in enumerate(items):
        y = top + index * row_h
        bar_w = value / peak * plot_w * 0.86
        draw.rectangle([(left, y + 6), (left + bar_w, y + row_h - 10)], fill=ACCENT_SOFT)
        draw.text((left - 14, y + row_h / 2), LABELS.get(label, label), fill=INK, font=small_font, anchor="rm")
        draw.text((left + bar_w + 10, y + row_h / 2), str(value), fill=MUTED, font=small_font, anchor="lm")
    image.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, default=Path("data/target/suikakoori"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    posts = [json.loads(line) for line in (args.capture / "posts-analysis.jsonl").open(encoding="utf-8")]
    timeline_chart(posts, args.out / "timeline.png")
    hours_chart(posts, args.out / "hours.png")
    composition_chart(posts, args.out / "composition.png")
    print(f"charts written to {args.out}")


if __name__ == "__main__":
    main()
