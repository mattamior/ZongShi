#!/usr/bin/env python3
"""Build the readable deliverables for a captured account: Markdown, Word, Excel.

Input is `threads.jsonl` from scripts/collect_threads.py (one record per root post,
`parts` in conversation order). Every deliverable keeps the full 主贴 + 回复1 + 回复2
(+ 收尾) text verbatim; nothing is truncated or paraphrased.

Usage:
    python3 scripts/build_report.py --threads data/target/b4s7s3-20261201/threads.jsonl \
        --account-handle b4s7s3 --out-dir docs/b4s7s3-20261201
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))
LABELS = ["① 主贴", "② 回复1", "③ 回复2", "④ 收尾"]


def split_blocks(text: str) -> list:
    """Split a post into visual paragraphs (blank line boundaries), keeping inner line breaks."""
    blocks = [block.strip("\n") for block in re.split(r"\n\s*\n", text.strip())]
    return [block for block in blocks if block.strip()]


def local_time(epoch: int | None) -> str:
    if not epoch:
        return "—"
    return datetime.fromtimestamp(int(epoch), TZ).strftime("%Y-%m-%d %H:%M")


def num(value) -> str:
    return f"{int(value or 0):,}"


def media_count(part: dict) -> int:
    media = part.get("media") or {}
    return len(media.get("all") or [])


def part_stats(parts: list) -> dict:
    lengths = [len(part["text"].strip()) for part in parts]
    return {
        "part_count": len(parts),
        "total_chars": sum(lengths),
        "lengths": lengths,
    }


def load_records(path: Path, min_views: int, max_views: int | None = None) -> list:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    records = [
        rec for rec in records
        if int(rec.get("root_views") or 0) >= min_views
        and (max_views is None or int(rec.get("root_views") or 0) < max_views)
        and rec.get("parts")
    ]
    records.sort(key=lambda rec: int(rec.get("root_views") or 0), reverse=True)
    return records


def distribution(records: list) -> str:
    buckets = [(5_000_000, "≥500万"), (3_000_000, "300–500万"), (2_000_000, "200–300万"), (1_000_000, "100–200万")]
    counts = {label: 0 for _, label in buckets}
    for rec in records:
        views = int(rec["root_views"])
        for floor, label in buckets:
            if views >= floor:
                counts[label] += 1
                break
    return "｜".join(f"{label} {counts[label]} 条" for _, label in buckets)


def bare_link(text: str) -> bool:
    return bool(re.fullmatch(r"https?://\S+", text.strip()))


def closing_kind(part: dict) -> str:
    """Classify the trailing part: prose thanks, or a bare quote-link to the next story."""
    if part.get("quote"):
        return "引用链接"
    return "裸链接" if bare_link(part["text"]) else "致谢文字"


def quote_lead(part: dict) -> str:
    blocks = split_blocks(part["quote"]["text"]) if part.get("quote") else []
    if not blocks:
        return ""
    return blocks[0].split("\n")[0].strip()


def closing_mix(records: list) -> str:
    counts = {"引用链接": 0, "裸链接": 0, "致谢文字": 0, "单帖引流": 0}
    for rec in records:
        counts["单帖引流" if rec["part_count"] < 3 else closing_kind(rec["parts"][-1])] += 1
    parts = []
    if counts["引用链接"]:
        parts.append(f"{counts['引用链接']} 条引用转发（本条无正文，指向另一篇故事）")
    if counts["致谢文字"]:
        parts.append(f"{counts['致谢文字']} 条致谢文字")
    if counts["裸链接"]:
        parts.append(f"{counts['裸链接']} 条裸链接")
    if counts["单帖引流"]:
        parts.append(f"{counts['单帖引流']} 条为单帖（正文＋1 条引流回复）")
    return "｜".join(parts) or "—"


def integrity_note(rec: dict) -> str:
    parts = rec["parts"]
    problems = []
    if rec.get("chain_gaps"):
        problems.append("链条断裂")
    if any(part["author_id"] != parts[0]["author_id"] for part in parts):
        problems.append("含他人回复")
    if len(parts) < 3:
        problems.append("少于3段")
    return "完整" if not problems else "｜".join(problems)


def build_markdown(records: list, meta: dict) -> str:
    lines = [f"# @{meta['handle']}（{meta['name']}）{meta['label']}阅读帖合集", ""]
    lines.append(f"> 采集时间 {meta['captured_at']}｜共 **{len(records)}** 组帖子（主贴阅读量 {meta['label']}）")
    lines.append("")
    lines.append("| 项目 | 内容 |")
    lines.append("|---|---|")
    lines.append(f"| 账号 | [@{meta['handle']}](https://x.com/{meta['handle']})（{meta['name']}） |")
    lines.append(f"| 账号 ID | `{meta['account_id']}` |")
    lines.append(f"| 粉丝 / 帖子数（采集时） | {num(meta['followers'])} / {num(meta['statuses'])} |")
    lines.append(f"| 简介 | {meta['description'] or '—'} |")
    lines.append(f"| 接口实际取到的帖子 | {num(meta['observed_statuses'])} 条（原创 {num(meta['observed_originals'])} 条） |")
    lines.append(f"| 已知缺口 | {meta['coverage_note']} |")
    lines.append(f"| 数据来源 | FxTwitter 公开接口 `/2/thread`，无登录、无 Cookie |")
    lines.append(f"| 入选口径 | 主贴自身阅读量 {meta['label']}；回复段阅读量单独标注，不作门槛 |")
    lines.append(f"| 覆盖区间 | {meta['span']} |")
    lines.append(f"| 阅读量合计 | {num(meta['total_views'])} |")
    lines.append(f"| 阅读量分布 | {meta['distribution']} |")
    lines.append(f"| 平均每帖字数 | {meta['avg_chars']} 字（三段合计，含收尾） |")
    lines.append(f"| 收尾构成 | {meta['closing_mix']} |")
    lines.append("")
    lines.append("**关于三段式**：故事正文固定为「主贴 → 回复1 → 回复2」三段。之后多有一条收尾回复（④）：多数是致谢文字，少数没有自己的文字，只有一条指向另一篇故事的引用链接。本文档把同一条对话链整条取回，逐段保留原文，未做删改；④ 不属于故事本体。")
    lines.append("")
    lines.append("**覆盖率说明**：数据来自第三方公开镜像（FxTwitter），不是账号官方导出。接口在覆盖区间之前返回空页，因此更早内容未取得；已删除、仅粉丝可见的帖子同样可能缺失。每条均保留源链接，可逐条核对。")
    lines.append("")
    lines.append("---")
    lines.append("")

    for index, rec in enumerate(records, 1):
        parts = rec["parts"]
        stats = part_stats(parts)
        root = parts[0]
        lines.append(f"## {index:02d}. {num(rec['root_views'])} 阅读｜{local_time(root['created_timestamp'])}")
        lines.append("")
        lines.append(
            f"**主贴互动**：❤ {num(root['likes'])}｜🔁 {num(root['reposts'])}｜💬 {num(root['replies'])}"
            f"｜🔖 {num(root['bookmarks'])}｜{stats['part_count']} 段 {num(stats['total_chars'])} 字"
        )
        lines.append("")
        lines.append(f"原帖：<{root['url']}>")
        lines.append("")
        if rec["part_count"] < 3:
            lines.append("> 本条是单帖（1 段正文＋1 条回复），不属于三段式故事。")
            lines.append("")
        for position, part in enumerate(parts):
            label = LABELS[position] if position < len(LABELS) else f"第{position + 1}段"
            if rec["part_count"] == 2 and position == 1:
                label = "② 引流回复"
            trailer = ""
            if position > 0 and closing_kind(part) == "引用链接":
                trailer = "｜引用转发，本条无正文"
            if media_count(part):
                trailer += f"｜{media_count(part)} 张图"
            lines.append(
                f"**{label}**（{len(part['text'].strip())} 字｜{num(part['views'])} 阅读｜❤ {num(part['likes'])}{trailer}）"
            )
            lines.append("")
            if position > 0 and closing_kind(part) == "引用链接":
                lines.append(f"被引用帖：<{part['quote']['url']}>")
                lines.append("")
                lines.append(f"开头：{quote_lead(part)}")
                lines.append("")
                continue
            for block in split_blocks(part["text"]):
                chunk = block.split("\n")
                for chunk_position, line in enumerate(chunk):
                    lines.append(line + ("  " if chunk_position < len(chunk) - 1 else ""))
                lines.append("")
        if rec.get("chain_gaps"):
            lines.append(f"> ⚠️ 链条缺口：{json.dumps(rec['chain_gaps'], ensure_ascii=False)}")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def build_docx(records: list, meta: dict, path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Hiragino Sans"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Hiragino Sans")

    title = document.add_heading(f"@{meta['handle']}（{meta['name']}）{meta['label']}阅读帖合集", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT

    intro = document.add_paragraph()
    run = intro.add_run(
        f"采集时间 {meta['captured_at']}｜共 {len(records)} 组帖子｜主贴阅读量 {meta['label']}｜"
        f"数据来源 FxTwitter 公开接口（无登录）。每条按「主贴 → 回复1 → 回复2」整条取回，保留原文。"
        f"接口为第三方镜像，不保证覆盖账号全部历史；每帖附源链接可核对。{meta['coverage_note']}"
    )
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    for index, rec in enumerate(records, 1):
        parts = rec["parts"]
        root = parts[0]
        document.add_heading(f"{index:02d}. {num(rec['root_views'])} 阅读｜{local_time(root['created_timestamp'])}", level=2)
        metrics = document.add_paragraph()
        run = metrics.add_run(
            f"❤ {num(root['likes'])}　🔁 {num(root['reposts'])}　💬 {num(root['replies'])}　"
            f"🔖 {num(root['bookmarks'])}　｜　{len(parts)} 段　{num(part_stats(parts)['total_chars'])} 字"
        )
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
        link = metrics.add_run(f"\n{root['url']}")
        link.font.size = Pt(8.5)
        link.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)

        for position, part in enumerate(parts):
            label = LABELS[position] if position < len(LABELS) else f"第{position + 1}段"
            if rec["part_count"] == 2 and position == 1:
                label = "② 引流回复"
            trailer = "｜引用转发，本条无正文" if position > 0 and closing_kind(part) == "引用链接" else ""
            if media_count(part):
                trailer += f"｜{media_count(part)} 张图"
            head = document.add_paragraph()
            run = head.add_run(f"{label}（{num(part['views'])} 阅读｜❤ {num(part['likes'])}{trailer}）")
            run.bold = True
            run.font.size = Pt(9.5)
            run.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)
            if position > 0 and closing_kind(part) == "引用链接":
                note = document.add_paragraph()
                note_run = note.add_run(f"被引用帖：{part['quote']['url']}\n开头：{quote_lead(part)}")
                note_run.font.size = Pt(9.5)
                note_run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
                continue
            for block in split_blocks(part["text"]):
                chunk = block.split("\n")
                for position, line in enumerate(chunk):
                    paragraph = document.add_paragraph()
                    paragraph.paragraph_format.space_after = Pt(8 if position == len(chunk) - 1 else 0)
                    paragraph.paragraph_format.line_spacing = 1.5
                    paragraph.add_run(line)
        document.add_paragraph()

    document.save(str(path))


def build_xlsx(records: list, meta: dict, path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "帖子台账"

    headers = [
        "序号", "主贴阅读", "日期", "段落数", "总字数",
        "主贴字数", "回复1字数", "回复2字数", "收尾字数", "收尾类型",
        "回复1阅读", "回复2阅读", "收尾阅读",
        "点赞", "转发", "回复", "书签", "完整性", "主贴链接", "图片数",
    ]
    sheet.append(headers)
    head_fill = PatternFill("solid", fgColor="E8EEF9")
    for column in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=column)
        cell.font = Font(bold=True)
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "B2"

    for index, rec in enumerate(records, 1):
        parts = rec["parts"]
        root = parts[0]
        lengths = [len(part["text"].strip()) for part in parts] + [0] * (4 - len(parts))
        views = [part["views"] for part in parts] + [None] * (4 - len(parts))
        sheet.append([
            index, int(rec["root_views"]), local_time(root["created_timestamp"])[:10], len(parts),
            part_stats(parts)["total_chars"],
            lengths[0], lengths[1], lengths[2], lengths[3], closing_kind(parts[-1]),
            views[1], views[2], views[3],
            root["likes"], root["reposts"], root["replies"], root["bookmarks"],
            integrity_note(rec), root["url"], sum(media_count(part) for part in parts),
        ])

    widths = [6, 12, 12, 7, 8, 9, 9, 9, 9, 13, 11, 11, 10, 8, 8, 8, 8, 11, 46, 8]
    for position, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + position)].width = width

    text_sheet = workbook.create_sheet("正文全文")
    text_headers = ["序号", "主贴阅读", "主贴链接", "① 主贴", "② 回复1", "③ 回复2", "④ 收尾", "④ 收尾类型", "④ 引用另一帖"]
    text_sheet.append(text_headers)
    for column in range(1, len(text_headers) + 1):
        cell = text_sheet.cell(row=1, column=column)
        cell.font = Font(bold=True)
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    text_sheet.freeze_panes = "A2"

    for index, rec in enumerate(records, 1):
        parts = rec["parts"]
        texts = [part["text"].strip() for part in parts] + [""] * (4 - len(parts))
        last = parts[-1]
        quoted = (last.get("quote") or {}).get("url") or ""
        text_sheet.append([index, int(rec["root_views"]), parts[0]["url"], *texts, closing_kind(last), quoted])
        row_index = text_sheet.max_row
        text_sheet.row_dimensions[row_index].height = 210
        for column in range(4, 8):
            text_sheet.cell(row=row_index, column=column).alignment = Alignment(wrap_text=True, vertical="top")
    for position, width in enumerate([6, 12, 44, 52, 52, 52, 34, 13, 42], 1):
        text_sheet.column_dimensions[chr(64 + position)].width = width

    summary = workbook.create_sheet("说明与统计")
    summary_rows = [
        ("账号", f"@{meta['handle']}（{meta['name']}）"),
        ("账号 ID", meta["account_id"]),
        ("主页", f"https://x.com/{meta['handle']}"),
        ("粉丝 / 帖子数（采集时）", f"{num(meta['followers'])} / {num(meta['statuses'])}"),
        ("简介", meta["description"] or "—"),
        ("采集时间", meta["captured_at"]),
        ("入选口径", f"主贴阅读量 {meta['label']}"),
        ("入选帖子数", len(records)),
        ("覆盖区间", meta["span"]),
        ("阅读量合计", num(meta["total_views"])),
        ("阅读量分布", meta["distribution"]),
        ("平均每帖字数", f"{meta['avg_chars']} 字"),
        ("收尾构成", meta["closing_mix"]),
        ("接口实际取到", f"{num(meta['observed_statuses'])} 条（原创 {num(meta['observed_originals'])} 条）"),
        ("已知缺口", meta["coverage_note"] or "—"),
        ("数据来源", "FxTwitter 公开接口 /2/thread；无登录、无 Cookie"),
        ("覆盖边界", "第三方镜像，不等于账号全部历史；已删除或上游未返回的帖子可能缺失"),
        ("三段式处理", "同一条对话链整条取回：主贴/回复1/回复2 为故事正文，收尾多为引用转发到下一篇故事（本身无文字）"),
    ]
    for key, value in summary_rows:
        summary.append([key, value])
    summary.column_dimensions["A"].width = 24
    summary.column_dimensions["B"].width = 92
    for row in summary.iter_rows(min_row=1, max_row=summary.max_row, min_col=1, max_col=1):
        row[0].font = Font(bold=True)

    workbook.save(str(path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=Path, required=True)
    parser.add_argument("--account-handle", required=True)
    parser.add_argument("--min-views", type=int, default=1_000_000)
    parser.add_argument("--max-views", type=int, default=None, help="exclusive upper bound")
    parser.add_argument("--label", default=None, help="reading on the cover, e.g. 10万–50万")
    parser.add_argument("--slug", default=None, help="file name suffix, e.g. 10w-50w")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--captured-at", default=None)
    parser.add_argument("--profile", type=Path, default=None, help="collection.json or profile JSON for account facts")
    parser.add_argument("--coverage-note", default="", help="plain sentence describing the known coverage gap")
    args = parser.parse_args()

    records = load_records(args.threads, args.min_views, args.max_views)
    if not records:
        raise SystemExit("no records above threshold")

    profile = {}
    collection = {}
    if args.profile and args.profile.exists():
        payload = json.loads(args.profile.read_text(encoding="utf-8"))
        profile = payload.get("account", payload.get("user", payload))
        collection = payload.get("collection", {}) if isinstance(payload.get("collection"), dict) else {}

    timestamps = [int(part["created_timestamp"]) for rec in records for part in rec["parts"] if part.get("created_timestamp")]
    meta = {
        "handle": args.account_handle,
        "name": profile.get("display_name") or profile.get("name") or args.account_handle,
        "account_id": profile.get("id") or "",
        "followers": profile.get("followers") or 0,
        "statuses": profile.get("reported_status_count_at_capture") or profile.get("statuses") or 0,
        "description": (profile.get("description") or "").replace("\n", " "),
        "captured_at": args.captured_at or datetime.now(TZ).strftime("%Y-%m-%d %H:%M"),
        "min_views": args.min_views,
        "max_views": args.max_views,
        "label": args.label or f"≥{args.min_views // 10000} 万",
        "total_views": sum(int(rec["root_views"]) for rec in records),
        "span": f"{local_time(min(timestamps))} → {local_time(max(timestamps))}" if timestamps else "—",
        "observed_statuses": collection.get("authored_statuses") or 0,
        "observed_originals": collection.get("original_count") or 0,
        "coverage_note": args.coverage_note or "",
        "distribution": distribution(records),
        "avg_chars": f"{(sum(part_stats(rec['parts'])['total_chars'] for rec in records) / len(records)):.0f}",
        "closing_mix": closing_mix(records),
    }

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{args.account_handle}-posts-{args.slug or ('over-' + str(args.min_views // 10000) + 'w')}"

    markdown_path = out_dir / f"{stem}.md"
    markdown_path.write_text(build_markdown(records, meta), encoding="utf-8")
    print(f"markdown: {markdown_path}")

    docx_path = out_dir / f"{stem}.docx"
    build_docx(records, meta, docx_path)
    print(f"docx: {docx_path}")

    xlsx_path = out_dir / f"{stem}.xlsx"
    build_xlsx(records, meta, xlsx_path)
    print(f"xlsx: {xlsx_path}")


if __name__ == "__main__":
    main()