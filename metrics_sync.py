"""Optional live metrics fetcher using yt-dlp (or pluggable fetcher) to sync Master Sheet views."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from master_sheet import (
    CSV_PATH,
    HISTORY_PATH,
    POSTING_LOG_PATH,
    PLATFORMS,
    _to_int,
    load_clips,
    load_posting_log,
    save_clips,
    save_posting_log,
    sync_outputs,
)

MetadataFetcher = Callable[[str], dict[str, Any] | None]


def ytdlp_fetch_metrics(url: str, *, timeout_sec: int = 20) -> dict[str, Any] | None:
    """Fetch view/like/comment counts for one public video URL using yt-dlp if installed."""
    ytdlp_bin = shutil.which("yt-dlp")
    if not ytdlp_bin or not url.startswith("http"):
        return None
    cmd = [ytdlp_bin, "--dump-single-json", "--no-warnings", "--skip-download", url]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, check=False)
        if res.returncode != 0 or not res.stdout.strip():
            return None
        data = json.loads(res.stdout)
        return {
            "views": _to_int(data.get("view_count")),
            "likes": _to_int(data.get("like_count")),
            "comments": _to_int(data.get("comment_count")),
        }
    except (subprocess.SubprocessError, json.JSONDecodeError):
        return None


def sync_live_metrics(
    *,
    fetcher: MetadataFetcher = ytdlp_fetch_metrics,
    csv_path: Path = CSV_PATH,
    log_path: Path = POSTING_LOG_PATH,
    history_path: Path = HISTORY_PATH,
) -> dict[str, Any]:
    """Refresh views for posted URLs in posting_log.csv and master_clips.csv, recording a daily snapshot."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    posts = load_posting_log(log_path)
    clips = load_clips(csv_path)
    updated_urls = 0

    for post in posts:
        url = post.get("url", "")
        if not url or "demo00" in url:
            continue
        metrics = fetcher(url)
        if not metrics:
            continue
        new_views = max(_to_int(post["views"]), _to_int(metrics.get("views")))
        post["views"] = str(new_views)
        post["likes"] = str(max(_to_int(post["likes"]), _to_int(metrics.get("likes"))))
        post["comments"] = str(max(_to_int(post["comments"]), _to_int(metrics.get("comments"))))
        post["last_synced_at"] = now_iso
        updated_urls += 1

    if updated_urls:
        save_posting_log(posts, log_path)

    # Also update master_clips URLs directly if any clip URL isn't in posting_log
    for clip in clips:
        for plat in PLATFORMS:
            url = clip.get(f"{plat}_url", "")
            if not url or "demo00" in url:
                continue
            matching_posts = [p for p in posts if p["clip_id"] == clip["clip_id"] and p["platform"] == plat]
            if matching_posts:
                agg = sum(_to_int(p["views"]) for p in matching_posts)
                clip[f"{plat}_views"] = str(max(_to_int(clip[f"{plat}_views"]), agg))
                if agg >= 100000:
                    clip[f"{plat}_status"] = "Viral Winner"
                continue
            metrics = fetcher(url)
            if metrics and _to_int(metrics.get("views")) > _to_int(clip[f"{plat}_views"]):
                clip[f"{plat}_views"] = str(_to_int(metrics["views"]))
                updated_urls += 1

    save_clips(clips, csv_path)
    analytics = sync_outputs(
        csv_path=csv_path,
        posting_log_path=log_path,
        history_path=history_path,
        record_snapshot=True,
    )
    return {
        "updated_urls": updated_urls,
        "total_views": analytics["total_views"],
        "breakout_clips_count": analytics["breakout_clips_count"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync live post metrics into GTA 6 Master Sheet.")
    parser.add_argument("--dry-check", action="store_true", help="Report whether yt-dlp is installed.")
    args = parser.parse_args()

    if args.dry_check:
        has_ytdlp = shutil.which("yt-dlp") is not None
        print(f"yt-dlp available: {has_ytdlp}")
        return

    res = sync_live_metrics()
    print(
        f"Live sync complete: updated {res['updated_urls']} URLs | "
        f"{res['total_views']:,} total views | {res['breakout_clips_count']} breakout alerts"
    )


if __name__ == "__main__":
    main()
