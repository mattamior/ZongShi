#!/usr/bin/env python3
"""Pull complete conversation threads for selected root posts via FxTwitter.

Reads a captured timeline (authored.jsonl from collect_target.py), picks root posts
(no `replying_to`) whose own view count clears a threshold, then fetches
`/2/thread/<id>` for each root so the whole 主贴 + 回复1 + 回复2 chain is captured
even when the listing glitched or a part fell off the pagination edge.

Public endpoint only: no cookies, tokens, or API keys.

Usage:
    python3 scripts/collect_threads.py --timeline data/target/b4s7s3-20261201/authored.jsonl \
        --account-id 2090801756053876736 --min-views 1000000 \
        --out-dir data/target/b4s7s3-20261201
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://api.fxtwitter.com/2/thread"
USER_AGENT = "zongshi-x-style-research/1.0 (public thread capture)"
RETRYABLE_STATUS = {404, 425, 429, 500, 502, 503, 504}
MAX_RETRIES = 5


def log(message: str) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}Z] {message}", flush=True)


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    last_error = "unknown"
    for attempt in range(MAX_RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = response.read()
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError("response is not a JSON object")
            return payload
        except urllib.error.HTTPError as error:
            last_error = f"HTTP {error.code}"
            if error.code not in RETRYABLE_STATUS or attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"API returned HTTP {error.code} for {url}") from error
            retry_after = error.headers.get("Retry-After", "")
            try:
                delay = max(1.0, min(120.0, float(retry_after)))
            except ValueError:
                delay = min(60.0, float(2 ** attempt) * 1.5 * random.uniform(0.8, 1.2))
            log(f"{last_error}; retry {attempt + 1}/{MAX_RETRIES} in {delay:.1f}s")
            time.sleep(delay)
        except (urllib.error.URLError, json.JSONDecodeError, ValueError) as error:
            last_error = f"{type(error).__name__}: {error}"
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"request failed for {url}: {last_error}") from error
            time.sleep(min(60.0, float(2 ** attempt)))
    raise RuntimeError(f"request failed after {MAX_RETRIES} attempts: {last_error}")


def is_link_only(status: dict) -> bool:
    return bool(re.fullmatch(r"https?://\S+", (status.get("text") or "").strip()))


def part_from_status(status: dict, position: int) -> dict:
    author = status.get("author") or {}
    quote = status.get("quote") if isinstance(status.get("quote"), dict) else None
    return {
        "order": position,
        "id": str(status.get("id")),
        "url": status.get("url"),
        "text": status.get("text") or "",
        "created_at": status.get("created_at"),
        "created_timestamp": status.get("created_timestamp"),
        "views": status.get("views"),
        "likes": status.get("likes"),
        "reposts": status.get("reposts"),
        "replies": status.get("replies"),
        "bookmarks": status.get("bookmarks"),
        "quotes": status.get("quotes"),
        "lang": status.get("lang"),
        "is_note_tweet": status.get("is_note_tweet"),
        "media": status.get("media"),
        "quote": {
            "id": str(quote.get("id")),
            "url": quote.get("url"),
            "text": quote.get("text") or "",
            "author_screen_name": (quote.get("author") or {}).get("screen_name"),
        } if quote else None,
        "author_id": str(author.get("id")),
        "author_screen_name": author.get("screen_name"),
        "replying_to": (status.get("replying_to") or {}).get("status"),
    }


def restore_prose_tail(record: dict, timeline_rows: list) -> dict:
    """When both chains stop at a promo link, swap in the 感謝 reply captured in the timeline."""
    last = record["parts"][-1]
    if not is_link_only(last) or record["part_count"] < 3:
        return record
    third_id = record["parts"][2]["id"]
    for row in timeline_rows:
        if (row.get("replying_to") or {}).get("status") != third_id:
            continue
        if is_link_only(row) or str((row.get("author") or {}).get("id")) != record["parts"][0]["author_id"]:
            continue
        record["parts"][-1] = part_from_status(row, len(record["parts"]) - 1)
        record["promo_links"] = [part["url"] for part in [last] if part.get("url")]
        return record
    return record


def build_record(payload: dict, root_id: str, fallback_views=None, tail_payload=None) -> dict:
    """Turn one /2/thread payload into the flat record the report builder consumes.

    X's thread endpoint may walk a side branch: when a story ends with several sibling
    replies (a 感謝 reply plus promo links), requesting the root can return a promo link
    while requesting the third part returns the real 感謝 reply. Callers pass both
    payloads; the chain whose tail is prose wins, then the longer chain.
    """
    chains = []
    if isinstance(payload.get("thread"), list):
        chains.append(payload["thread"])
    if tail_payload and isinstance(tail_payload.get("thread"), list):
        chains.append(tail_payload["thread"])
    chain = max(chains, key=lambda item: (bool(item) and not is_link_only(item[-1]), len(item))) if chains else []
    parts = [part_from_status(status, position) for position, status in enumerate(chain)]

    gaps = []
    for position, part in enumerate(parts):
        expected_parent = parts[position - 1]["id"] if position > 0 else None
        if part["replying_to"] != expected_parent:
            gaps.append({"order": position, "id": part["id"], "parent": part["replying_to"], "expected_parent": expected_parent})

    return {
        "root_id": root_id,
        "root_views": parts[0]["views"] if parts else fallback_views,
        "part_count": len(parts),
        "authors": sorted({part["author_screen_name"] for part in parts}),
        "chain_gaps": gaps,
        "parts": parts,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    }

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--min-views", type=int, default=1_000_000)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--sleep", type=float, default=1.1)
    parser.add_argument("--tail-dir", type=Path, default=None,
                        help="optional dir of /2/thread payloads keyed by root id, used to recover a prose tail")
    parser.add_argument("--reparse", action="store_true",
                        help="rebuild threads.jsonl from saved raw thread payloads; no network")
    args = parser.parse_args()

    account_id = str(args.account_id)
    rows = [json.loads(line) for line in args.timeline.read_text(encoding="utf-8").splitlines() if line.strip()]
    roots = [
        row for row in rows
        if str(row.get("author", {}).get("id")) == account_id
        and not row.get("replying_to")
        and int(row.get("views") or 0) >= args.min_views
    ]
    roots.sort(key=lambda item: int(item.get("views") or 0), reverse=True)
    log(f"{len(rows)} authored rows -> {len(roots)} roots with views >= {args.min_views:,}")

    threads_dir = args.out_dir / "threads"
    threads_dir.mkdir(parents=True, exist_ok=True)

    if args.reparse:
        timeline_rows = []
        if args.timeline and args.timeline.exists():
            timeline_rows = [json.loads(line) for line in args.timeline.read_text(encoding="utf-8").splitlines() if line.strip()]
        raw_files = sorted(threads_dir.glob("*.json"))
        out_path = args.out_dir / "threads.jsonl"
        with out_path.open("w", encoding="utf-8") as stream:
            for raw in raw_files:
                payload = json.loads(raw.read_text(encoding="utf-8"))
                tail_payload = None
                if args.tail_dir:
                    candidate = args.tail_dir / raw.name
                    if candidate.exists():
                        tail_payload = json.loads(candidate.read_text(encoding="utf-8"))
                record = build_record(payload, raw.stem, tail_payload=tail_payload)
                record = restore_prose_tail(record, timeline_rows)
                stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        log(f"reparsed {len(raw_files)} raw threads into {out_path}")
        return

    out_path = args.out_dir / "threads.jsonl"
    done = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["root_id"])
        log(f"resume: {len(done)} threads already captured")

    records = []
    if out_path.exists():
        records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    failures = []
    with out_path.open("a", encoding="utf-8") as stream:
        for index, root in enumerate(roots, 1):
            root_id = str(root["id"])
            if root_id in done:
                continue
            url = f"{BASE_URL}/{root_id}?language=en"
            try:
                payload = fetch_json(url)
            except RuntimeError as error:
                log(f"[{index}/{len(roots)}] {root_id} failed: {error}")
                failures.append({"root_id": root_id, "error": str(error)})
                time.sleep(5)
                continue
            (threads_dir / f"{root_id}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )

            record = build_record(payload, root_id, root.get("views"))
            records.append(record)
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            stream.flush()
            log(f"[{index}/{len(roots)}] {root_id}: {record['part_count']} parts, root views {record['root_views']:,}")
            time.sleep(args.sleep + random.uniform(0.0, 0.35))

    if failures:
        (args.out_dir / "thread-failures.json").write_text(
            json.dumps(failures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        log(f"{len(failures)} failures written to thread-failures.json")
    log(f"done: {len(records)} thread records")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()