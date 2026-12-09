#!/usr/bin/env python3
"""Recover posts that the live timeline no longer returns, from public mirrors.

Two sources are used, in this order:

1. **x-sou.com** keeps server-rendered copies of X profiles, including posts deleted
   afterwards, and its per-post pages still expose the original `video.twimg.com` /
   `pbs.twimg.com` URLs. One listing request per account, one detail request per post.
2. **Wayback Machine** archived some status pages as the syndication JSON payload
   (`data.text`, `data.created_at`, `includes.media[].variants`), which is structured
   and survives even when the mirror never saw the post.

Recovered rows are written under `<account_dir>/recovered/` and always carry a
`source` field so they can never be mistaken for a live capture. Nothing here is a
guarantee: only posts that some mirror crawled while they were still visible can be
recovered, and media URLs can stop resolving.

Standalone usage:
    python3 scripts/recover_archive.py --all
    python3 scripts/recover_archive.py --handle Wolfbaby719 --dry-run
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from watch_accounts import (  # noqa: E402 - sibling script, same folder
    DEFAULT_CONFIG,
    DEFAULT_ROOT,
    MAX_MEDIA_ATTEMPTS,
    append_jsonl,
    as_object,
    atomic_download,
    load_config,
    load_jsonl,
    log,
    now_utc,
    probe_video,
    sha256_file,
    write_json,
)

XSOU = "https://x-sou.com/en/u/{handle}"
XSOU_POST = "https://x-sou.com/en/u/{handle}/{status_id}"
ARCHIVE = "http://web.archive.org/cdx/search/cdx?url=twitter.com/{handle}*&output=json&fl=timestamp,original&collapse=urlkey&limit=500"
SNAPSHOT = "https://web.archive.org/web/{timestamp}id_/https://twitter.com/{handle}/status/{status_id}"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
CARD = re.compile(r'<a class="block p-4 pb-3" href="/en/u/([A-Za-z0-9_]+)/(\d{15,25})"')
TEXT = re.compile(r'class="text-slate-800[^"]*"[^>]*>(.*?)</p>', re.S)
DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4}), (\d{2}):(\d{2})")
VIDEO = re.compile(r"https://video\.twimg\.com/[^\"'\\ ]+")
PHOTO = re.compile(r"https://pbs\.twimg\.com/media/[A-Za-z0-9_\-]+")
RESOLUTION = re.compile(r"/(\d+)x(\d+)/")
TAG = re.compile(r"<[^>]+>")
LINK_MARK = re.compile(r"\[\s*网页链接\s*↗\s*\]")
WAYBACK_PREFIX = re.compile(r"^https?://web\.archive\.org/web/[^/]+/")
COOLDOWN_MINUTES = 45
RETRY_MIN_HOURS = 6


class MirrorBusy(RuntimeError):
    """The mirror answered 429; back off instead of hammering it."""


def fetch_bytes(url: str, attempts: int = 4, timeout: int = 60, pause: float = 0.0) -> bytes:
    last_error = "unknown"
    for attempt in range(attempts):
        if pause and attempt:
            time.sleep(pause)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = f"HTTP {error.code}"
            if error.code == 429:
                raise MirrorBusy(f"429 Too Many Requests for {url}") from error
            if attempt == attempts - 1:
                break
            time.sleep(float(2 ** attempt))
        except Exception as error:  # noqa: BLE001 - mirrors are flaky; retry then report
            last_error = str(error)
            if attempt == attempts - 1:
                break
            time.sleep(float(2 ** attempt))
    raise RuntimeError(f"request failed for {url}: {last_error}")


def fetch_html(url: str, attempts: int = 4) -> str:
    return fetch_bytes(url, attempts).decode("utf-8", "replace")


def clean_text(raw: str) -> str:
    text = TAG.sub(" ", raw)
    text = LINK_MARK.sub(" ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_listing(page: str, handle: str) -> list:
    """Return [{id, text, created_at}] in page order."""
    starts = [match for match in CARD.finditer(page) if match.group(1).casefold() == handle.casefold()]
    posts = []
    for index, match in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(page)
        chunk = page[match.start():end]
        text_match = TEXT.search(chunk)
        date_match = DATE.search(chunk)
        created = None
        if date_match:
            month, day, year, hour, minute = (int(value) for value in date_match.groups())
            created = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
        posts.append({
            "id": match.group(2),
            "text": clean_text(text_match.group(1)) if text_match else "",
            "created_at": created.isoformat() if created else None,
            "created_unix": int(created.timestamp()) if created else None,
        })
    return posts


def best_video(urls: list) -> str | None:
    """Pick the highest-resolution MP4 among candidate URLs."""
    best_url, best_area = None, -1
    for url in urls:
        if not url.endswith(".mp4") and ".mp4?" not in url:
            continue
        match = RESOLUTION.search(url)
        area = int(match.group(1)) * int(match.group(2)) if match else 0
        if area > best_area:
            best_url, best_area = url, area
    return best_url


def xsou_media(handle: str, status_id: str) -> dict:
    """Media URLs for one archived post, read from its x-sou detail page."""
    page = fetch_html(XSOU_POST.format(handle=handle, status_id=status_id))
    videos = list(dict.fromkeys(VIDEO.findall(page)))
    photos = []
    for url in PHOTO.findall(page):
        url = re.sub(r"\?.*$", "", url)
        if url not in photos:
            photos.append(url + "?name=orig")
    video = best_video(videos)
    return {"video": video, "photos": photos}


def unwrap(url: str) -> str:
    return WAYBACK_PREFIX.sub("", url)


def wayback_snapshot_ids(handle: str) -> list:
    """[(timestamp, status_id)] archived by the Wayback Machine, newest snapshot per id."""
    payload = json.loads(fetch_bytes(ARCHIVE.format(handle=handle), attempts=3, timeout=90).decode("utf-8"))
    if not isinstance(payload, list) or len(payload) < 2:
        return []
    newest = {}
    for row in payload[1:]:
        if not isinstance(row, list) or len(row) < 2:
            continue
        timestamp, url = str(row[0]), str(row[1])
        match = re.search(r"/status/(\d{15,25})$", url)
        if match:
            newest.setdefault(match.group(1), timestamp)
            newest[match.group(1)] = max(newest[match.group(1)], timestamp)
    return sorted(((timestamp, status_id) for status_id, timestamp in newest.items()), reverse=True)


def wayback_post(handle: str, timestamp: str, status_id: str) -> dict | None:
    """Parse one archived syndication snapshot into a post record (or None)."""
    raw = fetch_bytes(SNAPSHOT.format(timestamp=timestamp, handle=handle, status_id=status_id),
                      attempts=3, timeout=60, pause=3.0)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not data.get("text"):
        return None
    includes = payload.get("includes") or {}
    retweet_of = None
    for ref in data.get("referenced_tweets") or []:
        if isinstance(ref, dict) and ref.get("type") == "retweeted":
            retweet_of = str(ref.get("id") or "") or None
            break
    record = {
        "id": status_id,
        "created_at": data.get("created_at"),
        "created_unix": None,
        "text": data.get("text"),
        "in_reply_to": data.get("in_reply_to_user_id"),
        "metrics": data.get("public_metrics") or {},
        "source": "wayback machine",
        "snapshot": SNAPSHOT.format(timestamp=timestamp, handle=handle, status_id=status_id),
        "repost": bool(retweet_of),
        "repost_of": retweet_of,
        "repost_of_handle": None,
        "raw": raw,
        "media": [],
    }
    if retweet_of:
        # Name the account behind the retweet so a reader can tell whose video it is.
        origin = next((item for item in includes.get("tweets") or []
                       if isinstance(item, dict) and str(item.get("id")) == retweet_of), None)
        author_id = str((origin or {}).get("author_id") or "")
        author = next((item for item in includes.get("users") or []
                       if isinstance(item, dict) and str(item.get("id")) == author_id), None)
        record["repost_of_handle"] = (author or {}).get("username")
    if record["created_at"]:
        try:
            record["created_unix"] = int(datetime.fromisoformat(record["created_at"].replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
    for media in (payload.get("includes") or {}).get("media") or []:
        if not isinstance(media, dict):
            continue
        kind = media.get("type")
        if kind in {"video", "animated_gif"}:
            variants = [item for item in media.get("variants") or []
                        if isinstance(item, dict) and item.get("content_type") == "video/mp4" and item.get("url")]
            if variants:
                # Wayback's syndication payload spells it `bit_rate`; the public API
                # spells it `bitrate`. Reading only one of the two silently picked the
                # first variant, which is the smallest one.
                chosen = max(variants, key=lambda item: int(item.get("bitrate") or item.get("bit_rate") or 0))
                record["media"].append({
                    "type": "video",
                    "url": unwrap(str(chosen["url"])),
                    "poster": unwrap(str(media.get("preview_image_url") or "")) or None,
                    "width": media.get("width"), "height": media.get("height"),
                    "duration_ms": media.get("duration_ms"),
                })
        elif kind == "photo" and media.get("url"):
            record["media"].append({"type": "photo", "url": unwrap(str(media["url"]))})
    return record


def download_media(account_dir: Path, url: str, filename: str, kind: str, failures: dict,
                   stats: dict, dry_run: bool, width=None, height=None,
                   skip_download: bool = False) -> dict:
    dest = account_dir / "recovered" / "media" / filename
    item = {"type": kind, "source_url": url, "file": None, "bytes": None, "sha256": None,
            "width": width, "height": height, "status": "pending", "error": None}
    if dest.exists() and dest.stat().st_size > 1024:
        item.update(file=f"media/{filename}", bytes=dest.stat().st_size, status="ok")
    elif skip_download:
        # Retweets keep their text and poster only; the video is not stored.
        item.update(status="skipped", note="repost; video not downloaded")
    elif int((failures.get(filename) or {}).get("attempts") or 0) >= MAX_MEDIA_ATTEMPTS:
        item.update(status="failed", error="max attempts reached")
    elif dry_run:
        item.update(status="skipped")
    else:
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            prefix = "video/" if kind == "video" else "image/"
            size = atomic_download(url, dest, prefix)
            if kind == "video":
                probe_video(dest)
            item.update(file=f"media/{filename}", bytes=size, status="ok")
            failures.pop(filename, None)
            stats["downloaded"] += 1
            stats["bytes"] += size
            log(f"  recovered media {filename} ({size / 1e6:.1f} MB)")
        except Exception as error:  # noqa: BLE001 - recorded per item, retried next run
            failures[filename] = {"attempts": int((failures.get(filename) or {}).get("attempts") or 0) + 1,
                                  "error": str(error)[:300], "last_try_utc": now_utc()}
            item.update(status="failed", error=str(error)[:300])
            stats["failed"] += 1
            log(f"  recovered media FAILED {filename}: {error}")
    if item.get("file"):
        item["sha256"] = sha256_file(account_dir / "recovered" / item["file"])
    return item


def poster_map(recovered_dir: Path) -> dict:
    """`status_id` -> poster JPEG URL, read back from the archived Wayback payloads."""
    posters = {}
    raw_dir = recovered_dir / "raw"
    if not raw_dir.exists():
        return posters
    for path in sorted(raw_dir.glob("wayback-*.json")):
        try:
            payload = as_object(json.loads(path.read_text(encoding="utf-8")), "raw snapshot")
        except (OSError, ValueError):
            continue
        for media in (payload.get("includes") or {}).get("media") or []:
            if isinstance(media, dict) and media.get("preview_image_url"):
                posters[path.stem.removeprefix("wayback-")] = unwrap(str(media["preview_image_url"]))
                break
    return posters


def load_retries(recovered_dir: Path) -> dict:
    path = recovered_dir / "media" / ".retries.json"
    if not path.exists():
        return {}
    try:
        return as_object(json.loads(path.read_text(encoding="utf-8")), "retries")
    except (OSError, ValueError):
        return {}


def recently_tried(stamp: object, cutoff: datetime) -> bool:
    try:
        return datetime.fromisoformat(str(stamp)) > cutoff
    except (TypeError, ValueError):
        return False


def merge_retries(rows: list, retries: dict) -> list:
    """Overlay later download attempts on the append-only rows.

    `posts.jsonl` is append-only, so a media entry that failed on first sight keeps
    `status: failed` there; the retry log holds the file once a later run got it.
    """
    if not retries:
        return rows
    merged = []
    for row in rows:
        media = []
        for item in row.get("media") or []:
            item = dict(item)
            url = str(item.get("source_url") or "")
            entry = retries.get(url) or {}
            if item.get("status") != "ok":
                if entry.get("status") == "ok":
                    item.update(file=entry.get("file"), bytes=entry.get("bytes"),
                                sha256=entry.get("sha256"), status="ok", error=None)
                elif entry.get("status") == "permanent":
                    item["permanent_failure"] = True
            media.append(item)
            poster = retries.get(url + "#poster") or {}
            if poster.get("status") == "ok" and item.get("status") != "ok":
                media.append({"type": "photo", "source_url": poster.get("source_url"),
                              "file": poster.get("file"), "bytes": poster.get("bytes"),
                              "sha256": poster.get("sha256"), "status": "ok",
                              "note": "poster only; the video URL keeps returning an error"})
        merged.append(dict(row, media=media))
    return merged


def retry_failed_media(account_dir: Path, failures: dict, retries: dict, stats: dict,
                       dry_run: bool = False) -> dict:
    """Re-attempt media an earlier run could not fetch.

    Mirror and CDN urls fail for a while and then work again, so a failed item is
    retried on later runs until `MAX_MEDIA_ATTEMPTS` is spent, at most once per
    `RETRY_MIN_HOURS`. A video that never comes back keeps its poster frame.
    """
    recovered_dir = account_dir / "recovered"
    rows = load_jsonl(recovered_dir / "posts.jsonl")
    result = {"tried": 0, "downloaded": 0, "failed": 0, "permanent": 0, "posters": 0}
    if not rows:
        return result
    posters = poster_map(recovered_dir)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=RETRY_MIN_HOURS)

    for row in rows:
        status_id = str(row.get("id") or "")
        for index, item in enumerate(row.get("media") or [], start=1):
            url = str(item.get("source_url") or "")
            if not url or item.get("status") == "ok" or item.get("note"):
                continue
            kind = str(item.get("type") or "video")
            name = f"{status_id}_{index}.mp4" if kind == "video" else f"{status_id}_p{index}.jpg"
            entry = dict(retries.get(url) or {})
            seed = failures.get(name) or {}
            entry.setdefault("attempts", int(seed.get("attempts") or 0))
            entry.setdefault("last_try_utc", seed.get("last_try_utc"))
            entry.setdefault("kind", kind)
            entry.setdefault("name", name)
            entry["source_url"] = url
            retries[url] = entry
            if row.get("repost") and kind == "video":
                # Retweeted videos are not stored by policy, so there is nothing to retry.
                failures.pop(name, None)
                continue
            attempts = int(entry.get("attempts") or 0)
            if attempts >= MAX_MEDIA_ATTEMPTS:
                entry["status"] = "permanent"
                result["permanent"] += 1
                continue
            if dry_run or recently_tried(entry.get("last_try_utc"), cutoff):
                continue
            result["tried"] += 1
            try:
                prefix = "video/" if kind == "video" else "image/"
                size = atomic_download(url, recovered_dir / "media" / name, prefix)
                if kind == "video":
                    probe_video(recovered_dir / "media" / name)
                entry.update(attempts=attempts + 1, last_try_utc=now_utc(), status="ok",
                             file=f"media/{name}", bytes=size, error=None,
                             sha256=sha256_file(recovered_dir / "media" / name))
                failures.pop(name, None)
                stats["downloaded"] += 1
                stats["bytes"] += size
                result["downloaded"] += 1
                log(f"  retried media {name} ({size / 1e6:.1f} MB)")
                continue
            except Exception as error:  # noqa: BLE001 - recorded per item, retried next run
                entry.update(attempts=attempts + 1, last_try_utc=now_utc(),
                             status="failed", error=str(error)[:300])
                failures[name] = {"attempts": int(entry["attempts"]), "error": str(error)[:300],
                                  "last_try_utc": entry["last_try_utc"]}
                stats["failed"] += 1
                result["failed"] += 1
                log(f"  retried media FAILED {name}: {error}")
            if kind != "video" or entry.get("status") == "ok":
                continue
            # The video stays out of reach: keep the CDN poster so the post is not blank.
            poster_url = posters.get(status_id)
            if not poster_url:
                continue
            key = url + "#poster"
            poster = dict(retries.get(key) or {})
            if poster.get("status") == "ok" or recently_tried(poster.get("last_try_utc"), cutoff):
                continue
            poster_name = f"{status_id}_{index}_poster.jpg"
            try:
                size = atomic_download(poster_url, recovered_dir / "media" / poster_name, "image/")
                poster.update(source_url=poster_url, status="ok", file=f"media/{poster_name}",
                              bytes=size, last_try_utc=now_utc(), error=None,
                              sha256=sha256_file(recovered_dir / "media" / poster_name))
                stats["downloaded"] += 1
                stats["bytes"] += size
                result["posters"] += 1
                log(f"  poster only {poster_name} ({size / 1e3:.0f} kB)")
            except Exception as error:  # noqa: BLE001 - a missing poster must not stop the run
                poster.update(source_url=poster_url, status="failed", error=str(error)[:300],
                              last_try_utc=now_utc())
            retries[key] = poster

    # Failure bookkeeping for posts that are no longer archived would never be acted
    # on again; drop it so the file keeps describing real rows.
    known_ids = {str(row.get("id") or "") for row in rows}
    orphans = [name for name in list(failures) if name.split("_")[0] not in known_ids]
    for name in orphans:
        failures.pop(name, None)
    if orphans and not dry_run:
        log(f"  dropped {len(orphans)} failure entries for posts no longer archived")
    return result


def write_indexes(account_dir: Path, handle: str, account_id: str, retries: dict | None = None) -> None:
    rows = merge_retries(load_jsonl(account_dir / "recovered/posts.jsonl"), retries or {})
    write_json(account_dir / "recovered/manifest.json", {
        "generated_at_utc": now_utc(),
        "account": {"handle": handle, "id": account_id},
        "sources": {"x-sou": "https://x-sou.com/en/u/" + handle,
                    "wayback": "https://web.archive.org/web/*/twitter.com/" + handle + "/status/*"},
        "note": "Posts were deleted from the live timeline; rows are recovered copies, not live captures.",
        "post_count": len(rows),
        "posts": rows,
    })
    tmp = account_dir / "recovered/index.csv.tmp"
    with tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["status_id", "created_at_utc", "text", "url",
                                                    "media_count", "repost", "files", "source"])
        writer.writeheader()
        for row in sorted(rows, key=lambda item: item.get("created_unix") or 0):
            files = [item["file"] for item in row.get("media") or [] if item.get("file")]
            repost_of = row.get("repost_of_handle")
            writer.writerow({"status_id": row["id"], "created_at_utc": row.get("created_at"),
                             "text": " ".join(str(row.get("text") or "").split()),
                             "url": row.get("url") or f"https://x.com/{handle}/status/{row['id']}",
                             "media_count": len(row.get("media") or []),
                             "repost": ("RT @" + repost_of) if row.get("repost") else "",
                             "files": ";".join(files), "source": row.get("source")})
    os.replace(tmp, account_dir / "recovered/index.csv")


def recover_account(account: dict, account_dir: Path, live_ids: set, dry_run: bool = False,
                    wayback_limit: int = 20) -> dict:
    """Diff both mirrors against the live capture and archive whatever is missing."""
    handle = account["handle"]
    recovered_dir = account_dir / "recovered"
    posts_path = recovered_dir / "posts.jsonl"
    failures_path = recovered_dir / "media/.failures.json"
    stats = {"xsou_posts": 0, "wayback_posts": 0, "recovered_posts": 0, "downloaded": 0,
             "failed": 0, "bytes": 0, "error": None}
    failures = {}
    if failures_path.exists():
        failures = as_object(json.loads(failures_path.read_text(encoding="utf-8")), "failures")
    known = {str(row.get("id")) for row in load_jsonl(posts_path) if row.get("id")}
    candidates = []  # [{id, created_at, created_unix, text, url, source, media:[jobs]}]

    try:
        listing = fetch_html(XSOU.format(handle=handle))
        mirror_posts = parse_listing(listing, handle)
        stats["xsou_posts"] = len(mirror_posts)
        for post in mirror_posts:
            if post["id"] in live_ids or post["id"] in known:
                continue
            media = xsou_media(handle, post["id"])
            jobs = []
            if media["video"]:
                width, height = None, None
                match = RESOLUTION.search(media["video"])
                if match:
                    width, height = int(match.group(1)), int(match.group(2))
                jobs.append({"kind": "video", "url": media["video"], "name": f"{post['id']}_1.mp4",
                             "width": width, "height": height})
            for index, url in enumerate(media["photos"], start=1):
                jobs.append({"kind": "photo", "url": url, "name": f"{post['id']}_p{index}.jpg",
                             "width": None, "height": None})
            candidates.append(dict(post, url=f"https://x.com/{handle}/status/{post['id']}",
                                   source="x-sou mirror", jobs=jobs))
    except Exception as error:  # noqa: BLE001 - one mirror failing should not hide the other
        log(f"{handle}: x-sou pass failed - {error}")
        stats["error"] = f"x-sou: {error}"[:300]

    cooldown_path = recovered_dir / ".wayback-cooldown.json"
    cooldown_until = None
    if cooldown_path.exists():
        try:
            cooldown_until = datetime.fromisoformat(
                as_object(json.loads(cooldown_path.read_text(encoding="utf-8")), "cooldown").get("until_utc"))
        except (ValueError, TypeError, json.JSONDecodeError):
            cooldown_until = None
    if wayback_limit and cooldown_until and cooldown_until > datetime.now(timezone.utc):
        log(f"{handle}: Wayback asked us to back off until {cooldown_until.isoformat(timespec='minutes')}")
        wayback_limit = 0

    if wayback_limit:
        try:
            snapshots = wayback_snapshot_ids(handle)
            candidates_ids = {row["id"] for row in candidates}
            attempted = 0
            busy = 0
            for timestamp, status_id in snapshots:
                if status_id in live_ids or status_id in known or status_id in candidates_ids:
                    continue
                if attempted >= wayback_limit:
                    log(f"{handle}: wayback limit {wayback_limit} reached, snapshots queued for later runs")
                    break
                try:
                    post = wayback_post(handle, timestamp, status_id)
                except MirrorBusy:
                    # Wayback throttles playback in bursts; wait it out a little
                    # instead of abandoning the whole pass on the first 429.
                    busy += 1
                    if busy >= 3:
                        raise
                    delay = 60 * busy
                    log(f"{handle}: Wayback throttled; sleeping {delay}s before the next snapshot")
                    time.sleep(delay)
                    continue
                busy = 0
                attempted += 1
                if not post:
                    continue
                jobs = []
                for index, media in enumerate(post["media"], start=1):
                    extension = "mp4" if media["type"] == "video" else "jpg"
                    jobs.append({"kind": media["type"], "url": media["url"],
                                 "name": f"{status_id}_{index}.{extension}", "index": index,
                                 "width": media.get("width"), "height": media.get("height"),
                                 # only videos get a poster fallback; photos are the frame
                                 "poster": media.get("poster") if media["type"] == "video" else None})
                raw = post.pop("raw")
                if not dry_run:
                    raw_dir = recovered_dir / "raw"
                    raw_dir.mkdir(parents=True, exist_ok=True)
                    (raw_dir / f"wayback-{status_id}.json").write_bytes(raw)
                post["media"] = []
                candidates.append(dict(post, url=f"https://x.com/{handle}/status/{status_id}",
                                       source="wayback machine", jobs=jobs))
                stats["wayback_posts"] += 1
        except MirrorBusy as error:
            deadline = datetime.now(timezone.utc) + timedelta(minutes=COOLDOWN_MINUTES)
            write_json(cooldown_path, {"until_utc": deadline.isoformat(timespec="seconds"),
                                       "reason": str(error)[:200]})
            log(f"{handle}: Wayback rate limited; next attempt after {deadline.isoformat(timespec='minutes')}")
            stats["error"] = (stats["error"] or "") + f" wayback: rate limited"[:300]
        except Exception as error:  # noqa: BLE001
            log(f"{handle}: wayback pass failed - {error}")
            stats["error"] = (stats["error"] or "") + f" wayback: {error}"[:300]

    rows = []
    for post in candidates:
        repost = bool(post.get("repost"))
        record = {
            "id": post["id"],
            "created_at": post.get("created_at"),
            "created_unix": post.get("created_unix"),
            "text": post.get("text"),
            "url": post["url"],
            "source": post["source"],
            "repost": repost,
            "repost_of": post.get("repost_of"),
            "repost_of_handle": post.get("repost_of_handle"),
            "in_reply_to": post.get("in_reply_to"),
            "metrics": post.get("metrics") or {},
            "first_seen_utc": now_utc(),
            "media": [],
        }
        for job in post["jobs"]:
            # Retweets keep their text and poster; the reposted video is not stored.
            skip = repost and job["kind"] == "video"
            item = download_media(account_dir, job["url"], job["name"], job["kind"],
                                  failures, stats, dry_run, job.get("width"), job.get("height"),
                                  skip_download=skip)
            record["media"].append(item)
            # The CDN sometimes drops the video but keeps the poster JPEG; keep that
            # frame so the post still shows what it was, clearly marked as a poster.
            if item["status"] in {"failed", "skipped"} and job.get("poster"):
                poster = download_media(account_dir, job["poster"],
                                        f"{post['id']}_{job.get('index', 1)}_poster.jpg", "photo",
                                        failures, stats, dry_run)
                poster["note"] = ("poster only; retweeted video not stored"
                                  if item["status"] == "skipped"
                                  else "poster only; video URL returned an error")
                record["media"].append(poster)
        rows.append(record)

    stats["recovered_posts"] = len(rows)
    retries = load_retries(recovered_dir)
    retried = retry_failed_media(account_dir, failures, retries, stats, dry_run)
    stats["retried"] = retried["tried"]
    stats["retried_downloaded"] = retried["downloaded"]
    stats["posters"] = retried["posters"]
    stats["permanent_failures"] = retried["permanent"]
    if not dry_run:
        if rows:
            append_jsonl(posts_path, rows)
        failures_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(failures_path, failures)
        write_json(recovered_dir / "media" / ".retries.json", retries)
        # The manifest is derived, and the retry log can change it without any new
        # post, so it is always rebuilt from rows + overlay.
        write_indexes(account_dir, handle, account["id"], retries)
        try:
            from build_deleted_summary import build as build_summary
            build_summary(account_dir.parent)
        except Exception as error:  # noqa: BLE001 - a stale summary must not fail the run
            log(f"{handle}: summary refresh failed - {error}")
    log(f"{handle}: x-sou={stats['xsou_posts']} wayback_new={stats['wayback_posts']} "
        f"recovered={len(rows)} media={stats['downloaded']} failed={stats['failed']} "
        f"retried={retried['tried']}/{retried['downloaded']} posters={retried['posters']} "
        f"permanent={retried['permanent']}")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--handle", action="append", default=None)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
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

    for account in accounts:
        account_dir = args.root / account["slug"]
        live_ids = {str(row["id"]) for row in load_jsonl(account_dir / "posts.jsonl") if row.get("id")}
        recover_account(account, account_dir, live_ids, args.dry_run, args.wayback_limit)


if __name__ == "__main__":
    main()
