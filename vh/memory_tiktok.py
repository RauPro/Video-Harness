"""Metadata-only import from TikTok's public channel listing."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from .memory import VideoRecord, write_record

_CHANNEL = re.compile(r"https://(?:www\.)?tiktok\.com/@([\w.]+)[/]?", re.ASCII | re.I)
_TAG = re.compile(r"(?<!\w)#(\w+)")


def import_tiktok(url: str, directory: Path, *, limit: int | None = None) -> tuple[int, int]:
    channel = _CHANNEL.fullmatch(url)
    if not channel:
        raise ValueError("expected a TikTok channel URL such as https://www.tiktok.com/@handle")
    command = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--skip-download",
        "--flat-playlist",
        "--socket-timeout",
        "15",
        "--dump-single-json",
    ]
    if limit is not None:
        command.extend(["--playlist-end", str(limit)])
    result = subprocess.run([*command, url], capture_output=True, text=True, encoding="utf-8", timeout=180)
    if result.returncode:
        error = result.stderr.strip().splitlines()[-1:] or ["yt-dlp returned an error"]
        if "No module named yt_dlp" in error[0]:
            raise ValueError("run this command with `uv run --extra download vh memory import-tiktok …`")
        raise ValueError(error[0])
    entries = json.loads(result.stdout).get("entries") or []
    handle = channel[1]
    added = skipped = 0
    for entry in entries:
        if not entry or not re.fullmatch(r"[0-9]+", str(entry.get("id", ""))):
            continue
        video_id = str(entry["id"])
        listed = urlsplit(entry.get("url") or entry.get("webpage_url") or "")
        if listed.path and listed.path.lower().rstrip("/") not in (video_id, f"/@{handle.lower()}/video/{video_id}"):
            continue
        timestamp = entry.get("timestamp")
        uploaded = entry.get("upload_date")
        published = (
            datetime.strptime(uploaded, "%Y%m%d").date()
            if uploaded
            else datetime.fromtimestamp(timestamp, UTC).date()
            if timestamp is not None
            else None
        )
        description = (entry.get("description") or "").strip()
        record = VideoRecord(
            id=video_id,
            url=f"https://www.tiktok.com/@{handle}/video/{video_id}",
            date=published,
            title=(entry.get("title") or "").strip() or f"TikTok {video_id}",
            description=description,
            tags=list(dict.fromkeys(_TAG.findall(description))),
        )
        try:
            write_record(directory, record)
        except FileExistsError:
            skipped += 1
        else:
            added += 1
    if not (added or skipped):
        raise ValueError("TikTok returned no usable public videos; no records were written")
    return added, skipped
