#!/usr/bin/env python3
"""Download the media of a captured FxTwitter timeline into a local folder.

Reads `originals.jsonl` (or any JSONL of status rows), writes one file per media
item plus a `media/manifest.json` that maps status id -> local files. Photos are
fetched at `?name=large` (long edge <= 2048) for inspection; the original URL is
kept in the manifest. Videos keep the poster thumbnail and, with --videos, the
highest <=720p MP4 plus frames extracted by ffmpeg.

Usage:
    python3 scripts/fetch_media.py --capture data/target/<name>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import urllib.request
from pathlib import Path

USER_AGENT = "zongshi-x-style-research/1.0 (media capture)"


def download(url: str, dest: Path, retries: int = 4) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        return True
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = response.read()
            if not payload:
                raise ValueError("empty body")
            dest.write_bytes(payload)
            return True
        except Exception as error:  # noqa: BLE001 - retry all transient failures
            if attempt == retries - 1:
                print(f"FAILED {url}: {error}", flush=True)
                return False
            time.sleep(2 * (attempt + 1))
    return False


def pick_video(matches: list) -> str | None:
    chosen = None
    for item in matches:
        if item.get("container") != "mp4" or not item.get("url"):
            continue
        if chosen is None:
            chosen = item
            continue
        if int(item.get("bitrate") or 0) > int(chosen.get("bitrate") or 0):
            chosen = item
    return chosen.get("url") if chosen else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--videos", action="store_true", help="also fetch MP4 + frames")
    parser.add_argument("--frames", type=int, default=4)
    args = parser.parse_args()

    rows = [json.loads(line) for line in (args.capture / "originals.jsonl").open(encoding="utf-8")]
    media_dir = args.capture / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for row in rows:
        status_id = row["id"]
        entry = {
            "status_id": status_id,
            "created_at": row.get("created_at"),
            "views": row.get("views"),
            "likes": row.get("likes"),
            "items": [],
        }
        all_media = (row.get("media") or {}).get("all") or []
        for index, media in enumerate(all_media, start=1):
            kind = media.get("type")
            record = {"type": kind, "source_url": media.get("url"), "files": []}
            if kind == "photo":
                url = str(media.get("url") or "").split("?")[0] + "?name=large"
                dest = media_dir / f"{status_id}_{index}.jpg"
                if download(url, dest):
                    record["files"].append(dest.name)
            elif kind == "video":
                poster = media.get("thumbnail_url")
                if poster:
                    dest = media_dir / f"{status_id}_{index}_poster.jpg"
                    if download(poster, dest):
                        record["files"].append(dest.name)
                if args.videos:
                    url = pick_video(media.get("formats") or [])
                    dest = media_dir / f"{status_id}_{index}.mp4"
                    if url and download(url, dest):
                        record["files"].append(dest.name)
                        for frame_index in range(args.frames):
                            frame = media_dir / f"{status_id}_{index}_f{frame_index}.jpg"
                            if frame.exists():
                                record["files"].append(frame.name)
                                continue
                            duration = float(media.get("duration") or 0) or 3.0
                            ts = duration * (frame_index + 0.5) / args.frames
                            subprocess.run(
                                ["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ts:.2f}",
                                 "-i", str(dest), "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2",
                                 str(frame)],
                                check=False,
                            )
                            if frame.exists():
                                record["files"].append(frame.name)
            record["duration"] = media.get("duration")
            record["width"] = media.get("width")
            record["height"] = media.get("height")
            entry["items"].append(record)
        manifest.append(entry)
        print(f"{status_id}: {len(entry['items'])} media", flush=True)

    (media_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    files = list(media_dir.glob("*"))
    total = sum(f.stat().st_size for f in files if f.is_file())
    print(f"done: {len(files)} files, {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
