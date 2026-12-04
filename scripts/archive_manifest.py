#!/usr/bin/env python3
"""Write a checksum manifest for one capture directory so the snapshot can be verified later.

The manifest records what was captured, from which public endpoint, over which time
window, and a SHA-256 for every stored file (raw pages, thread payloads, derived JSONL).
It does not re-download anything and does not assert that the capture is complete.

Usage:
    python3 scripts/archive_manifest.py --capture-dir data/target/b4s7s3-20261201 \
        --handle b4s7s3 --docs-dir docs/b4s7s3-20261201
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SKIP_NAMES = {"manifest.json"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_lines(path: Path) -> int:
    with path.open("rb") as stream:
        return sum(1 for line in stream if line.strip())


def inventory(root: Path) -> list:
    rows = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in SKIP_NAMES:
            continue
        rows.append(
            {
                "path": str(path.relative_to(root)),
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--handle", required=True)
    parser.add_argument("--docs-dir", type=Path, default=None)
    args = parser.parse_args()

    capture: Path = args.capture_dir
    collection = {}
    collection_path = capture / "collection.json"
    if collection_path.exists():
        collection = json.loads(collection_path.read_text(encoding="utf-8"))

    threads_path = capture / "threads.jsonl"
    threads = [json.loads(line) for line in threads_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    bands = {
        "gte_1m": sum(1 for row in threads if row["root_views"] >= 1_000_000),
        "500k_1m": sum(1 for row in threads if 500_000 <= row["root_views"] < 1_000_000),
        "100k_500k": sum(1 for row in threads if 100_000 <= row["root_views"] < 500_000),
        "below_100k": sum(1 for row in threads if row["root_views"] < 100_000),
    }

    files = inventory(capture)
    docs = inventory(args.docs_dir) if args.docs_dir and args.docs_dir.exists() else []
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "account": {
            "handle": args.handle,
            "profile_url": f"https://x.com/{args.handle}",
            **{key: value for key, value in (collection.get("account") or {}).items() if key != "profile_url"},
        },
        "source": collection.get("source", {}),
        "collection": collection.get("collection", {}),
        "derived": {
            "thread_records": len(threads),
            "part_records": sum(row.get("part_count", 0) for row in threads),
            "threads_by_main_views": bands,
            "data_file": "threads.jsonl",
        },
        "deliverables": [
            {"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"]} for row in docs
        ],
        "coverage_note": collection.get("coverage_note", ""),
        "files": files,
    }
    (capture / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"manifest: {capture / 'manifest.json'} ({len(files)} capture files, {len(docs)} deliverables)")


if __name__ == "__main__":
    main()