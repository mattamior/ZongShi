#!/usr/bin/env python3
"""Watch public X accounts and archive every new post with its photos and videos.

One run per account:
  1. reads the timeline newest-first through the public FxTwitter API;
  2. appends statuses never seen before to `<dir>/posts.jsonl` (idempotent, deduped by id);
  3. downloads each photo at `name=orig` and each video/gif at its highest-bitrate MP4,
     skipping any file already on disk;
  4. rewrites `media/manifest.json`, `index.csv` and `state.json` so the folder explains
     itself, and appends one record per run to `runs.jsonl`.

The watcher sends no cookies, tokens or API keys. Deleted, withheld or protected
posts may be missing, so the capture is a best-effort archive, not a complete one.
When a scan reaches the end of the timeline, previously known posts that no longer
appear are logged to `missing.jsonl` (deleted or made private after capture).

Usage:
    python3 scripts/watch_accounts.py --all
    python3 scripts/watch_accounts.py --handle Langbaby719
    python3 scripts/watch_accounts.py --all --dry-run --max-pages 2
"""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "data/target/watch/accounts.json"
DEFAULT_ROOT = ROOT / "data/target/watch"
API = "https://api.fxtwitter.com"
PAGE_SIZE = 100
MAX_MEDIA_ATTEMPTS = 6
UA_JSON = "zongshi-x-watch/1.0 (public timeline archive)"
UA_MEDIA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
RETRYABLE_STATUS = {404, 425, 429, 500, 502, 503, 504}
FFMPEG = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(message: str) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}Z] {message}", flush=True)


def as_object(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def as_list(value: object, label: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a JSON array")
    return value


def write_json(path: Path, payload: object) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_download(url: str, dest: Path, expected_prefix: str, attempts: int = 4) -> int:
    """Stream `url` to `dest` via a .part file; validate the content type."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last_error = "unknown"
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA_MEDIA})
            with urllib.request.urlopen(request, timeout=180) as response:
                content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip()
                if expected_prefix and not content_type.startswith(expected_prefix):
                    raise ValueError(f"unexpected content-type {content_type!r}")
                size = 0
                with part.open("wb") as stream:
                    for chunk in iter(lambda: response.read(1 << 20), b""):
                        stream.write(chunk)
                        size += len(chunk)
            if size <= 1024:
                raise ValueError(f"body too small ({size} bytes)")
            os.replace(part, dest)
            return size
        except Exception as error:  # noqa: BLE001 - every failure is retried below
            last_error = str(error)
            part.unlink(missing_ok=True)
            if attempt == attempts - 1:
                break
            time.sleep(min(30.0, 2.0 * (attempt + 1)) + random.uniform(0, 1))
    raise RuntimeError(f"download failed: {last_error}")


def fetch_json(url: str, attempts: int = 6) -> tuple:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA_JSON})
    last_error = "unknown"
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = response.read()
            return body, as_object(json.loads(body), "API response")
        except urllib.error.HTTPError as error:
            last_error = f"HTTP {error.code}"
            if error.code not in RETRYABLE_STATUS or attempt == attempts - 1:
                break
            retry_after = error.headers.get("Retry-After", "")
            try:
                delay = max(1.0, min(120.0, float(retry_after)))
            except (TypeError, ValueError):
                delay = min(60.0, float(2 ** attempt) * 1.5 * random.uniform(0.8, 1.2))
            log(f"{last_error}; retry {attempt + 1}/{attempts} in {delay:.1f}s")
            time.sleep(delay)
        except urllib.error.URLError as error:
            last_error = f"network error: {error.reason}"
            if attempt == attempts - 1:
                break
            time.sleep(min(60.0, float(2 ** attempt) * 1.5))
        except json.JSONDecodeError:
            last_error = "invalid JSON"
            if attempt == attempts - 1:
                break
            time.sleep(min(60.0, float(2 ** attempt)))
    raise RuntimeError(f"request failed for {url}: {last_error}")


def pick_video_url(media: dict) -> str:
    """Highest-bitrate MP4 variant; falls back to the direct `url`."""
    best = None
    for item in media.get("formats") or []:
        if not isinstance(item, dict) or item.get("container") != "mp4" or not item.get("url"):
            continue
        if best is None or int(item.get("bitrate") or 0) > int(best.get("bitrate") or 0):
            best = item
    if best:
        return str(best["url"])
    return str(media.get("url") or "")


def photo_url(url: str) -> str:
    return re.sub(r"\?.*$", "", url) + "?name=orig"


def probe_video(path: Path) -> float:
    """Validate the MP4 container and decode one frame; return duration when known.

    ffprobe is not installed on every machine, so bytes and a one-frame decode are
    used instead: an HTML error page or a truncated download fails both checks.
    """
    with path.open("rb") as stream:
        head = stream.read(12)
    if len(head) < 12 or head[4:8] != b"ftyp":
        raise ValueError("not an MP4 container")
    if not Path(FFMPEG).exists():
        return 0.0
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:v:0",
         "-frames:v", "1", "-f", "null", "-"],
        capture_output=True, text=True, check=False, timeout=180,
    )
    if result.returncode != 0:
        raise ValueError(f"undecodable video: {result.stderr.strip()[-200:]}")
    match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def load_jsonl(path: Path) -> list:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                log(f"skipping corrupt line in {path.name}")
    return rows


def append_jsonl(path: Path, rows: list) -> None:
    if not rows:
        return
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def load_config(path: Path) -> list:
    if not path.exists():
        raise SystemExit(f"accounts config not found: {path}")
    payload = as_object(json.loads(path.read_text(encoding="utf-8")), "accounts config")
    accounts = []
    for entry in as_list(payload.get("accounts"), "accounts"):
        entry = as_object(entry, "account entry")
        handle = str(entry.get("handle") or "").strip()
        account_id = str(entry.get("id") or "").strip()
        if not handle or not account_id:
            raise SystemExit(f"account entry needs handle and id: {entry!r}")
        accounts.append({"handle": handle, "id": account_id, "slug": str(entry.get("slug") or handle.lower())})
    if not accounts:
        raise SystemExit("accounts config lists no accounts")
    return accounts


def scan_timeline(account: dict, known: set, max_pages: int, with_replies: int = 1) -> dict:
    profile_url = f"{API}/2/profile/id:{account['id']}"
    _, profile_response = fetch_json(profile_url)
    profile = as_object(profile_response.get("user"), "profile.user")
    if str(profile.get("id")) != account["id"]:
        raise RuntimeError(f"profile resolved unexpected id {profile.get('id')!r}")
    if str(profile.get("screen_name") or "").casefold() != account["handle"].casefold():
        raise RuntimeError(f"profile resolved unexpected handle {profile.get('screen_name')!r}")

    rows = []
    cursor = None
    seen_cursors = set()
    pages = 0
    quiet_pages = 0
    complete = False
    while pages < max_pages:
        query = f"?count={PAGE_SIZE}&with_replies={with_replies}"
        if cursor:
            query += "&cursor=" + urllib.parse.quote(cursor, safe="")
        url = f"{API}/2/profile/id:{account['id']}/statuses{query}"
        _, response = fetch_json(url)
        if response.get("code") != 200:
            raise RuntimeError(f"timeline API returned code {response.get('code')!r}")
        page_rows = [item for item in as_list(response.get("results"), "response.results") if isinstance(item, dict)]
        pages += 1
        rows.extend(page_rows)
        if not page_rows:
            complete = True
            break
        cursor_object = response.get("cursor")
        next_cursor = cursor_object.get("bottom") if isinstance(cursor_object, dict) else None
        if not next_cursor:
            complete = True
            break
        if next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        fresh = sum(1 for item in page_rows if str(item.get("id")) not in known)
        quiet_pages = quiet_pages + 1 if fresh == 0 else 0
        if quiet_pages >= 2:
            break
        time.sleep(1.0 + random.uniform(0.0, 0.5))

    return {
        "profile": {
            "handle": str(profile.get("screen_name") or account["handle"]),
            "id": str(profile.get("id")),
            "display_name": profile.get("name"),
            "profile_url": f"https://x.com/{account['handle']}",
            "followers": profile.get("followers"),
            "statuses": profile.get("statuses"),
            "media_count": profile.get("media_count"),
            "joined": profile.get("joined"),
        },
        "rows": rows,
        "pages": pages,
        "complete": complete,
    }


def plan_media(status: dict) -> list:
    """Turn a status's `media.all` into concrete download jobs."""
    jobs = []
    for index, media in enumerate((status.get("media") or {}).get("all") or [], start=1):
        if not isinstance(media, dict):
            continue
        kind = str(media.get("type") or "")
        if kind == "photo" and media.get("url"):
            jobs.append({
                "index": index, "type": "photo", "source_url": photo_url(str(media["url"])),
                "filename": f"{status['id']}_{index}.jpg", "content_prefix": "image/",
                "width": media.get("width"), "height": media.get("height"), "duration": None,
            })
        elif kind in {"video", "gif"}:
            url = pick_video_url(media)
            if not url:
                continue
            jobs.append({
                "index": index, "type": kind, "source_url": url,
                "filename": f"{status['id']}_{index}.mp4", "content_prefix": "video/",
                "width": media.get("width"), "height": media.get("height"),
                "duration": media.get("duration"), "thumbnail_url": media.get("thumbnail_url"),
            })
    return jobs


def fetch_media(account_dir: Path, posts: list, failures: dict) -> dict:
    media_dir = account_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    # Reuse digests from the previous manifest: re-hashing every archived video on
    # every poll would dominate the run time once the archive grows.
    prior_digests = {}
    manifest_path = media_dir / "manifest.json"
    if manifest_path.exists():
        try:
            prior = as_object(json.loads(manifest_path.read_text(encoding="utf-8")), "manifest")
            for entry in prior.get("items") or []:
                for item in entry.get("items") or []:
                    if item.get("file") and item.get("sha256"):
                        prior_digests[str(item["file"])] = (item.get("bytes"), str(item["sha256"]))
        except (ValueError, json.JSONDecodeError):
            prior_digests = {}
    stats = {"downloaded": 0, "skipped": 0, "failed": 0, "bytes": 0}
    entries = []
    for status in posts:
        jobs = plan_media(status)
        entry = {
            "status_id": status["id"],
            "url": f"https://x.com/{status['author']['screen_name']}/status/{status['id']}" if isinstance(status.get("author"), dict) else None,
            "created_at": status.get("created_at"),
            "is_reply": bool(status.get("replying_to")),
            "reply_to": (status.get("replying_to") or {}).get("screen_name"),
            "text": status.get("text"),
            "views": status.get("views"),
            "likes": status.get("likes"),
            "items": [],
        }
        for job in jobs:
            dest = media_dir / job["filename"]
            record = {
                "type": job["type"], "source_url": job["source_url"], "file": None,
                "bytes": None, "sha256": None, "width": job.get("width"), "height": job.get("height"),
                "duration": job.get("duration"), "status": "pending", "error": None,
            }
            if dest.exists() and dest.stat().st_size > 1024:
                record.update(file=f"media/{job['filename']}", bytes=dest.stat().st_size, status="ok")
                stats["skipped"] += 1
            else:
                failure = failures.get(job["filename"]) or {}
                if int(failure.get("attempts") or 0) >= MAX_MEDIA_ATTEMPTS:
                    record.update(status="failed", error=str(failure.get("error") or "max attempts reached"))
                    stats["failed"] += 1
                else:
                    try:
                        size = atomic_download(job["source_url"], dest, job["content_prefix"])
                        if job["type"] in {"video", "gif"}:
                            if not record["duration"]:
                                record["duration"] = probe_video(dest)
                            else:
                                probe_video(dest)
                        record.update(file=f"media/{job['filename']}", bytes=size, status="ok")
                        failures.pop(job["filename"], None)
                        stats["downloaded"] += 1
                        stats["bytes"] += size
                        log(f"  media {job['filename']} ({size / 1e6:.1f} MB)")
                    except Exception as error:  # noqa: BLE001 - recorded per item, returned to caller
                        attempts = int(failure.get("attempts") or 0) + 1
                        failures[job["filename"]] = {
                            "attempts": attempts, "error": str(error)[:300], "last_try_utc": now_utc(),
                        }
                        record.update(status="failed", error=str(error)[:300])
                        stats["failed"] += 1
                        log(f"  media FAILED {job['filename']}: {error}")
            if record.get("file"):
                path = account_dir / record["file"]
                if record["status"] == "ok" and record["file"] in prior_digests:
                    cached_bytes, cached_sha = prior_digests[record["file"]]
                    if cached_bytes == record["bytes"]:
                        record["sha256"] = cached_sha
                        entry["items"].append(record)
                        continue
                record["sha256"] = sha256_file(path)
            entry["items"].append(record)
        entries.append(entry)
    return {"entries": entries, "stats": stats}


def write_index(account_dir: Path, posts: list, manifest_entries: list, missing: set) -> None:
    by_id = {entry["status_id"]: entry for entry in manifest_entries}
    path = account_dir / "index.csv"
    tmp = path.with_name(path.name + ".tmp")
    fields = ["status_id", "created_at_utc", "is_reply", "text", "url", "likes", "reposts", "replies",
              "views", "media_count", "files", "missing"]
    with tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for status in posts:
            entry = by_id.get(status["id"], {"items": []})
            files = [item["file"] for item in entry["items"] if item.get("file")]
            text = " ".join(str(status.get("text") or "").split())
            writer.writerow({
                "status_id": status["id"],
                "created_at_utc": status.get("created_at"),
                "is_reply": "yes" if status.get("replying_to") else "",
                "text": text,
                "url": entry.get("url") or f"https://x.com/i/status/{status['id']}",
                "likes": status.get("likes"),
                "reposts": status.get("reposts"),
                "replies": status.get("replies"),
                "views": status.get("views"),
                "media_count": len(entry["items"]),
                "files": ";".join(files),
                "missing": "yes" if status["id"] in missing else "",
            })
    os.replace(tmp, path)


def process_account(account: dict, args) -> dict:
    account_dir = args.root / account["slug"]
    account_dir.mkdir(parents=True, exist_ok=True)
    lock_path = account_dir / ".lock"
    lock_stream = lock_path.open("w")
    try:
        fcntl.flock(lock_stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_stream.close()
        log(f"{account['slug']}: another run holds the lock, skipping")
        return {"account": account["slug"], "skipped": True}

    started_at = now_utc()
    posts_path = account_dir / "posts.jsonl"
    failures_path = account_dir / "media" / ".failures.json"
    missing_path = account_dir / "missing.jsonl"
    state_path = account_dir / "state.json"
    run = {"account": account["slug"], "handle": account["handle"], "started_at_utc": started_at,
           "new_posts": 0, "new_media": 0, "bytes_downloaded": 0, "failed_media": 0,
           "pages": 0, "scan_complete": None, "total_posts": 0, "error": None}
    try:
        posts = load_jsonl(posts_path)
        known = {str(post["id"]) for post in posts if post.get("id")}
        failures = {}
        if failures_path.exists():
            failures = as_object(json.loads(failures_path.read_text(encoding="utf-8")), "failures")
        missing_ids = {str(row.get("status_id")) for row in load_jsonl(missing_path) if row.get("status_id")}

        scan = scan_timeline(account, known, args.max_pages, args.with_replies)
        run["pages"] = scan["pages"]
        run["scan_complete"] = scan["complete"]
        account_id = scan["profile"]["id"]
        authored = []
        for status in scan["rows"]:
            if status.get("reposted_by") is not None:
                continue
            author = status.get("author")
            if not isinstance(author, dict) or str(author.get("id")) != account_id:
                continue
            if str(status.get("id")) in known:
                continue
            authored.append(status)
        authored.sort(key=lambda item: int(item.get("created_timestamp") or 0))
        if not args.dry_run:
            append_jsonl(posts_path, authored)
        posts.extend(authored)
        posts.sort(key=lambda item: int(item.get("created_timestamp") or 0))
        run["new_posts"] = len(authored)

        seen_ids = {str(item.get("id")) for item in scan["rows"]}
        if scan["complete"]:
            gone = [post for post in posts if str(post["id"]) not in seen_ids and str(post["id"]) not in missing_ids]
            if gone and not args.dry_run:
                append_jsonl(missing_path, [
                    {"status_id": post["id"], "handle": account["handle"], "first_missing_utc": now_utc(),
                     "last_seen_text": post.get("text")}
                    for post in gone
                ])
            missing_ids.update(str(post["id"]) for post in gone)

        media = fetch_media(account_dir, posts, failures) if not args.dry_run else {
            "entries": [{"status_id": post["id"], "items": [], "url": None} for post in posts],
            "stats": {"downloaded": 0, "skipped": 0, "failed": 0, "bytes": 0},
        }
        if not args.dry_run:
            write_json(failures_path, failures)
            write_json(account_dir / "media/manifest.json", {
                "generated_at_utc": now_utc(),
                "account": scan["profile"],
                "source": "FxTwitter public API, no authentication",
                "items": media["entries"],
            })
            write_index(account_dir, posts, media["entries"], missing_ids)
        run.update(new_media=media["stats"]["downloaded"], bytes_downloaded=media["stats"]["bytes"],
                   failed_media=media["stats"]["failed"], total_posts=len(posts))

        # Deleted posts are invisible to the live timeline; the x-sou mirror often still
        # has them, so every run also diffs it and archives anything missing.
        recovered = {"recovered_posts": 0, "downloaded": 0, "bytes": 0, "error": None}
        if not args.dry_run and not args.no_recover:
            try:
                from recover_archive import recover_account
                recovered = recover_account(account, account_dir, {str(post["id"]) for post in posts},
                                            wayback_limit=args.wayback_limit)
            except Exception as error:  # noqa: BLE001 - mirror trouble must not fail the live capture
                recovered["error"] = str(error)[:300]
                log(f"{account['slug']}: archive recovery failed - {error}")
        run.update(recovered_posts=recovered.get("recovered_posts", 0),
                   recovered_media=recovered.get("downloaded", 0),
                   recovered_bytes=recovered.get("bytes", 0),
                   recover_error=recovered.get("error"))

        timestamps = [int(post["created_timestamp"]) for post in posts if post.get("created_timestamp")]
        previous = {}
        if state_path.exists():
            previous = as_object(json.loads(state_path.read_text(encoding="utf-8")), "state")
        state = {
            "handle": scan["profile"]["handle"],
            "id": account_id,
            "display_name": scan["profile"]["display_name"],
            "profile_url": scan["profile"]["profile_url"],
            "followers": scan["profile"]["followers"],
            "first_run_at_utc": previous.get("first_run_at_utc") or started_at,
            "last_run_at_utc": started_at,
            "last_success_at_utc": now_utc(),
            "consecutive_failures": 0,
            "posts_known": len(posts),
            "posts_missing": len(missing_ids),
            "newest_post_id": posts[-1]["id"] if posts else None,
            "newest_created_at": posts[-1].get("created_at") if posts else None,
            "oldest_created_at": posts[0].get("created_at") if posts else None,
            "reported_statuses": scan["profile"]["statuses"],
            "last_run": run,
        }
        if not args.dry_run:
            write_json(state_path, state)
            append_jsonl(account_dir / "runs.jsonl", [dict(run, finished_at_utc=now_utc())])
        log(f"{account['slug']}: {len(authored)} new post(s), {media['stats']['downloaded']} media file(s), "
            f"{len(posts)} total, scan_complete={scan['complete']}")
    except Exception as error:  # noqa: BLE001 - one account failing must not stop the other
        run["error"] = str(error)[:500]
        run["finished_at_utc"] = now_utc()
        if not args.dry_run:
            append_jsonl(account_dir / "runs.jsonl", [run])
            state_path_exists = state_path.exists()
            previous = as_object(json.loads(state_path.read_text(encoding="utf-8")), "state") if state_path_exists else {}
            write_json(state_path, dict(previous, last_run_at_utc=started_at, last_error=run["error"],
                                        consecutive_failures=int(previous.get("consecutive_failures") or 0) + 1))
        log(f"{account['slug']}: FAILED - {error}")
        return {"account": account["slug"], "ok": False, "error": run["error"], "run": run}
    finally:
        fcntl.flock(lock_stream, fcntl.LOCK_UN)
        lock_stream.close()
    return {"account": account["slug"], "ok": True, "run": run}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="parent folder for per-account dirs")
    parser.add_argument("--handle", action="append", default=None, help="limit to these handles (repeatable)")
    parser.add_argument("--all", action="store_true", help="process every account in the config")
    parser.add_argument("--max-pages", type=int, default=30)
    parser.add_argument("--with-replies", type=int, default=1, choices=(0, 1),
                        help="1: also archive the account's replies; 0: only standalone posts")
    parser.add_argument("--dry-run", action="store_true", help="fetch and report, write nothing")
    parser.add_argument("--no-recover", action="store_true", help="skip the mirror pass for deleted posts")
    parser.add_argument("--wayback-limit", type=int, default=20,
                        help="max Wayback snapshots fetched per account per run (0 disables that pass)")
    args = parser.parse_args()

    accounts = load_config(args.config)
    if args.handle:
        wanted = {handle.casefold() for handle in args.handle}
        accounts = [account for account in accounts if account["handle"].casefold() in wanted]
        if not accounts:
            raise SystemExit(f"no configured account matches {sorted(wanted)}")
    elif not args.all:
        raise SystemExit("pass --all or --handle <name>")

    results = [process_account(account, args) for account in accounts]
    total_new = sum(result.get("run", {}).get("new_posts", 0) for result in results if result.get("ok"))
    total_media = sum(result.get("run", {}).get("new_media", 0) for result in results if result.get("ok"))
    total_recovered = sum(result.get("run", {}).get("recovered_posts", 0) for result in results if result.get("ok"))
    failed = [result for result in results if not result.get("ok")]
    print(f"[summary] accounts={len(results)} new_posts={total_new} new_media={total_media} "
          f"recovered_posts={total_recovered} failed={len(failed)}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
