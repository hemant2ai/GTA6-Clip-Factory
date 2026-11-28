"""Cross-platform Master Sheet, Multi-Account Ledger, Velocity Tracker, and Bounty Engine."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
CSV_PATH = DATA_DIR / "master_clips.csv"
POSTING_LOG_PATH = DATA_DIR / "posting_log.csv"
HISTORY_PATH = DATA_DIR / "history.csv"
TIMESTAMPS_PATH = DATA_DIR / "timestamps_bank.json"
JSON_PATH = DATA_DIR / "master_tracker.json"
README_PATH = ROOT_DIR / "README.md"

PLATFORMS = ("youtube_shorts", "tiktok", "instagram_reels", "x_twitter", "kick_snap")

FIELDNAMES = [
    "clip_id",
    "title",
    "source_vod",
    "start_sec",
    "end_sec",
    "duration_sec",
    "layout_preset",
    "facecam_corner",
    "hook_text",
    "hook_variant",
    "copyright_safety",
    "campaign_cpm_usd",
    "output_file",
    "created_at",
    "youtube_shorts_status",
    "youtube_shorts_views",
    "youtube_shorts_url",
    "tiktok_status",
    "tiktok_views",
    "tiktok_url",
    "instagram_reels_status",
    "instagram_reels_views",
    "instagram_reels_url",
    "x_twitter_status",
    "x_twitter_views",
    "x_twitter_url",
    "kick_snap_status",
    "kick_snap_views",
    "kick_snap_url",
    "notes",
]

POST_LOG_FIELDS = [
    "post_id",
    "clip_id",
    "platform",
    "account_handle",
    "language",
    "status",
    "views",
    "likes",
    "comments",
    "url",
    "posted_at",
    "last_synced_at",
]

HISTORY_FIELDS = ["snapshot_date", "clip_id", "total_views"]

SAFE_COPYRIGHT_TAGS = {
    "voice_plus_sfx",
    "game_sfx_only",
    "radio_stripped",
    "licensed_bgm",
    "raw_risk",
}


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def normalize_clip_row(raw: dict[str, Any]) -> dict[str, str]:
    """Ensure every clip CSV row contains all expected columns with clean defaults."""
    start_s = round(_to_float(raw.get("start_sec"), 0.0), 2)
    end_s = round(_to_float(raw.get("end_sec"), start_s), 2)
    dur = (
        round(max(0.0, end_s - start_s), 2)
        if raw.get("duration_sec") in (None, "")
        else round(_to_float(raw.get("duration_sec"), 0.0), 2)
    )

    row: dict[str, str] = {}
    for col in FIELDNAMES:
        val = raw.get(col, "")
        row[col] = "" if val is None else str(val).strip()

    row["start_sec"] = f"{start_s:g}"
    row["end_sec"] = f"{end_s:g}"
    row["duration_sec"] = f"{dur:g}"
    row["layout_preset"] = row["layout_preset"] or "split_cam"
    row["facecam_corner"] = row["facecam_corner"] or "top_left"
    row["hook_variant"] = row["hook_variant"] or "A"
    row["copyright_safety"] = row["copyright_safety"] if row["copyright_safety"] in SAFE_COPYRIGHT_TAGS else "game_sfx_only"
    row["campaign_cpm_usd"] = f"{_to_float(row['campaign_cpm_usd'], 1.25):.2f}"
    row["created_at"] = row["created_at"] or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for p in PLATFORMS:
        s_col = f"{p}_status"
        v_col = f"{p}_views"
        row[s_col] = row[s_col] or "Not Posted"
        row[v_col] = str(_to_int(row[v_col], 0))
    return row


def load_clips(csv_path: Path = CSV_PATH) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return [normalize_clip_row(r) for r in csv.DictReader(handle) if r.get("clip_id")]


def save_clips(rows: list[dict[str, Any]], csv_path: Path = CSV_PATH) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [normalize_clip_row(r) for r in rows]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(normalized)


def load_posting_log(log_path: Path = POSTING_LOG_PATH) -> list[dict[str, str]]:
    if not log_path.exists():
        return []
    with log_path.open("r", encoding="utf-8", newline="") as handle:
        out: list[dict[str, str]] = []
        for row in csv.DictReader(handle):
            if not row.get("post_id"):
                continue
            out.append({k: str(row.get(k, "") or "").strip() for k in POST_LOG_FIELDS})
        return out


def save_posting_log(rows: list[dict[str, Any]], log_path: Path = POSTING_LOG_PATH) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=POST_LOG_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: str(r.get(k, "") or "").strip() for k in POST_LOG_FIELDS})


def load_history(history_path: Path = HISTORY_PATH) -> list[dict[str, str]]:
    if not history_path.exists():
        return []
    with history_path.open("r", encoding="utf-8", newline="") as handle:
        return [
            {k: str(r.get(k, "") or "").strip() for k in HISTORY_FIELDS}
            for r in csv.DictReader(handle)
            if r.get("clip_id")
        ]


def record_history_snapshot(
    rows: list[dict[str, str]],
    *,
    history_path: Path = HISTORY_PATH,
    snapshot_date: str | None = None,
) -> None:
    """Append or update today's view snapshot for each clip in data/history.csv."""
    today = snapshot_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    existing = load_history(history_path)
    keyed: dict[tuple[str, str], dict[str, str]] = {
        (r["snapshot_date"], r["clip_id"]): r for r in existing
    }
    for row in rows:
        total_v = sum(_to_int(row.get(f"{p}_views"), 0) for p in PLATFORMS)
        keyed[(today, row["clip_id"])] = {
            "snapshot_date": today,
            "clip_id": row["clip_id"],
            "total_views": str(total_v),
        }

    history_path.parent.mkdir(parents=True, exist_ok=True)
    sorted_rows = sorted(keyed.values(), key=lambda x: (x["snapshot_date"], x["clip_id"]))
    with history_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HISTORY_FIELDS)
        writer.writeheader()
        writer.writerows(sorted_rows)


def compute_velocity_map(
    rows: list[dict[str, str]],
    history_rows: list[dict[str, str]],
) -> dict[str, int]:
    """Compute recent view delta per clip compared against its prior recorded snapshot."""
    per_clip: dict[str, list[tuple[str, int]]] = {}
    for h in history_rows:
        per_clip.setdefault(h["clip_id"], []).append((h["snapshot_date"], _to_int(h["total_views"])))

    deltas: dict[str, int] = {}
    for row in rows:
        cid = row["clip_id"]
        cur_views = sum(_to_int(row.get(f"{p}_views"), 0) for p in PLATFORMS)
        hist = sorted(per_clip.get(cid, []), key=lambda x: x[0])
        if not hist:
            deltas[cid] = 0
        elif len(hist) == 1:
            deltas[cid] = max(0, cur_views - hist[0][1])
        else:
            prev_views = hist[-2][1] if hist[-1][1] == cur_views else hist[-1][1]
            deltas[cid] = max(0, cur_views - prev_views)
    return deltas


def load_timestamps_bank(timestamps_path: Path = TIMESTAMPS_PATH) -> list[dict[str, Any]]:
    if not timestamps_path.exists():
        return []
    try:
        data = json.loads(timestamps_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def find_overlaps(
    rows: list[dict[str, str]],
    source_vod: str,
    start_sec: float,
    end_sec: float,
    ignore_clip_id: str = "",
) -> list[dict[str, str]]:
    """Return existing clips from the same source VOD whose timestamps overlap [start_sec, end_sec]."""
    src_norm = source_vod.strip().lower()
    if not src_norm:
        return []
    overlaps: list[dict[str, str]] = []
    for row in rows:
        if ignore_clip_id and row.get("clip_id") == ignore_clip_id:
            continue
        if row.get("source_vod", "").strip().lower() != src_norm:
            continue
        ex_start = _to_float(row.get("start_sec"))
        ex_end = _to_float(row.get("end_sec"))
        if start_sec < ex_end and end_sec > ex_start:
            overlaps.append(row)
    return overlaps


def next_clip_id(rows: list[dict[str, str]], prefix: str = "GTA6") -> str:
    max_num = 0
    for row in rows:
        cid = row.get("clip_id", "")
        if "-" in cid:
            tail = cid.rsplit("-", 1)[-1]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"{prefix}-{max_num + 1:03d}"


def next_post_id(rows: list[dict[str, str]]) -> str:
    max_num = 0
    for row in rows:
        pid = row.get("post_id", "")
        if "-" in pid:
            tail = pid.rsplit("-", 1)[-1]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"POST-{max_num + 1:03d}"


def log_account_post(
    *,
    clip_id: str,
    platform: str,
    account_handle: str,
    language: str = "EN",
    status: str = "Posted",
    views: int = 0,
    likes: int = 0,
    comments: int = 0,
    url: str = "",
    allow_duplicate_account: bool = False,
    log_path: Path = POSTING_LOG_PATH,
    csv_path: Path = CSV_PATH,
) -> dict[str, str]:
    """Record a post to a specific channel handle & language with per-account duplicate protection."""
    if platform not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform}'.")
    handle = account_handle.strip()
    if not handle:
        raise ValueError("account_handle is required.")

    posts = load_posting_log(log_path)
    existing_idx = next(
        (
            i
            for i, p in enumerate(posts)
            if p["clip_id"] == clip_id
            and p["platform"] == platform
            and p["account_handle"].lower() == handle.lower()
        ),
        None,
    )
    if existing_idx is not None and not allow_duplicate_account and not url:
        raise ValueError(
            f"Clip '{clip_id}' already logged for {platform} account '{handle}'. "
            "Pass --url or --allow-duplicate-account to update."
        )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = now_iso[:10]
    entry = {
        "post_id": posts[existing_idx]["post_id"] if existing_idx is not None else next_post_id(posts),
        "clip_id": clip_id,
        "platform": platform,
        "account_handle": handle,
        "language": language.upper(),
        "status": status,
        "views": str(max(0, int(views))),
        "likes": str(max(0, int(likes))),
        "comments": str(max(0, int(comments))),
        "url": url.strip(),
        "posted_at": posts[existing_idx]["posted_at"] if existing_idx is not None else today,
        "last_synced_at": now_iso,
    }
    if existing_idx is not None:
        posts[existing_idx] = entry
    else:
        posts.append(entry)
    save_posting_log(posts, log_path)

    # Aggregate views across all accounts for this (clip_id, platform) back into master_clips.csv
    clips = load_clips(csv_path)
    target_clip = next((c for c in clips if c["clip_id"] == clip_id), None)
    if target_clip is not None:
        matching = [p for p in posts if p["clip_id"] == clip_id and p["platform"] == platform]
        agg_views = sum(_to_int(p["views"]) for p in matching)
        best_post = max(matching, key=lambda p: _to_int(p["views"]))
        target_clip[f"{platform}_views"] = str(agg_views)
        target_clip[f"{platform}_status"] = "Viral Winner" if agg_views >= 100000 else best_post["status"]
        if best_post["url"]:
            target_clip[f"{platform}_url"] = best_post["url"]
        save_clips(clips, csv_path)

    return entry


def enrich_clip(
    row: dict[str, str],
    *,
    repost_threshold: int = 25000,
    recent_delta: int = 0,
    breakout_delta: int = 15000,
    account_posts: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    platform_views = {p: _to_int(row.get(f"{p}_views"), 0) for p in PLATFORMS}
    platform_status = {p: row.get(f"{p}_status", "Not Posted") for p in PLATFORMS}
    total_views = sum(platform_views.values())
    cpm = _to_float(row.get("campaign_cpm_usd"), 0.0)
    est_payout = round((total_views / 1000.0) * cpm, 2)

    top_platform = max(PLATFORMS, key=lambda p: platform_views[p])
    top_views = platform_views[top_platform]
    pending_platforms = [p for p in PLATFORMS if platform_status[p] in ("Not Posted", "Cut", "Draft")]

    return {
        **row,
        "total_views": total_views,
        "views_delta_recent": recent_delta,
        "is_breakout": recent_delta >= breakout_delta,
        "est_payout_usd": est_payout,
        "top_platform": top_platform if top_views > 0 else "none",
        "top_views": top_views,
        "pending_platforms": pending_platforms,
        "repost_priority": top_views >= repost_threshold and len(pending_platforms) > 0,
        "account_posts_count": len(account_posts or []),
        "accounts": sorted({p["account_handle"] for p in (account_posts or []) if p.get("account_handle")}),
        "languages": sorted({p["language"] for p in (account_posts or []) if p.get("language")}),
    }


def generate_bounty_report(
    clips: list[dict[str, Any]],
    *,
    min_views: int = 5000,
    min_duration: float = 15.0,
    cpm_override: float | None = None,
    cap_per_clip_usd: float = 1000.0,
) -> dict[str, Any]:
    """Validate clips against paid clipping bounty rules and compute itemized qualifying payouts."""
    qualifying: list[dict[str, Any]] = []
    disqualified: list[dict[str, Any]] = []

    for clip in clips:
        views = _to_int(clip.get("total_views") or sum(_to_int(clip.get(f"{p}_views")) for p in PLATFORMS))
        dur = _to_float(clip.get("duration_sec"))
        safety = clip.get("copyright_safety", "game_sfx_only")
        cpm = cpm_override if cpm_override is not None else _to_float(clip.get("campaign_cpm_usd"), 1.25)

        reasons: list[str] = []
        if dur < min_duration:
            reasons.append(f"Duration {dur}s < {min_duration}s")
        if views < min_views:
            reasons.append(f"Views {views:,} < {min_views:,}")
        if safety == "raw_risk":
            reasons.append("Copyright risk (raw_risk radio audio)")

        payout = min(cap_per_clip_usd, round((views / 1000.0) * cpm, 2)) if not reasons else 0.0
        entry = {
            "clip_id": clip["clip_id"],
            "title": clip["title"],
            "duration_sec": dur,
            "copyright_safety": safety,
            "total_views": views,
            "cpm_usd": cpm,
            "payout_usd": payout,
            "qualified": len(reasons) == 0,
            "reasons": reasons,
        }
        if entry["qualified"]:
            qualifying.append(entry)
        else:
            disqualified.append(entry)

    total_bounty_usd = round(sum(x["payout_usd"] for x in qualifying), 2)
    return {
        "rules": {
            "min_views": min_views,
            "min_duration": min_duration,
            "cap_per_clip_usd": cap_per_clip_usd,
            "cpm_override": cpm_override,
        },
        "qualifying_count": len(qualifying),
        "disqualified_count": len(disqualified),
        "total_bounty_usd": total_bounty_usd,
        "qualifying": sorted(qualifying, key=lambda x: x["payout_usd"], reverse=True),
        "disqualified": disqualified,
    }


def build_analytics(
    rows: list[dict[str, str]],
    *,
    repost_threshold: int = 25000,
    breakout_delta: int = 15000,
    posting_log: list[dict[str, str]] | None = None,
    history_rows: list[dict[str, str]] | None = None,
    timestamps_bank: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    posts = posting_log if posting_log is not None else load_posting_log()
    history = history_rows if history_rows is not None else load_history()
    timestamps = timestamps_bank if timestamps_bank is not None else load_timestamps_bank()
    velocity_map = compute_velocity_map(rows, history)

    posts_by_clip: dict[str, list[dict[str, str]]] = {}
    for p in posts:
        posts_by_clip.setdefault(p["clip_id"], []).append(p)

    enriched = [
        enrich_clip(
            r,
            repost_threshold=repost_threshold,
            recent_delta=velocity_map.get(r["clip_id"], 0),
            breakout_delta=breakout_delta,
            account_posts=posts_by_clip.get(r["clip_id"], []),
        )
        for r in rows
    ]

    platform_totals = {p: sum(_to_int(r.get(f"{p}_views"), 0) for r in rows) for p in PLATFORMS}
    platform_posted_counts = {
        p: sum(1 for r in rows if r.get(f"{p}_status", "") in ("Posted", "Viral Winner"))
        for p in PLATFORMS
    }

    format_stats: dict[str, dict[str, Any]] = {}
    safety_counts: dict[str, int] = {}
    for item in enriched:
        fmt = item["layout_preset"]
        slot = format_stats.setdefault(fmt, {"clips": 0, "views": 0, "payout_usd": 0.0})
        slot["clips"] += 1
        slot["views"] += item["total_views"]
        slot["payout_usd"] = round(slot["payout_usd"] + item["est_payout_usd"], 2)

        sec = item["copyright_safety"]
        safety_counts[sec] = safety_counts.get(sec, 0) + 1

    for slot in format_stats.values():
        slot["avg_views"] = round(slot["views"] / slot["clips"]) if slot["clips"] else 0

    repost_queue = [
        {
            "clip_id": item["clip_id"],
            "title": item["title"],
            "top_platform": item["top_platform"],
            "top_views": item["top_views"],
            "pending_platforms": item["pending_platforms"],
            "hook_variant": item["hook_variant"],
            "copyright_safety": item["copyright_safety"],
        }
        for item in sorted(enriched, key=lambda x: x["top_views"], reverse=True)
        if item["repost_priority"]
    ]

    breakout_clips = [
        {
            "clip_id": item["clip_id"],
            "title": item["title"],
            "views_delta_recent": item["views_delta_recent"],
            "total_views": item["total_views"],
            "pending_platforms": item["pending_platforms"],
        }
        for item in sorted(enriched, key=lambda x: x["views_delta_recent"], reverse=True)
        if item["is_breakout"]
    ]

    accounts_summary: dict[str, dict[str, Any]] = {}
    for p in posts:
        acc = p["account_handle"]
        entry = accounts_summary.setdefault(
            acc,
            {"account_handle": acc, "platform": p["platform"], "language": p["language"], "posts": 0, "views": 0},
        )
        entry["posts"] += 1
        entry["views"] += _to_int(p["views"])

    total_views = sum(item["total_views"] for item in enriched)
    total_payout = round(sum(item["est_payout_usd"] for item in enriched), 2)
    bounty_summary = generate_bounty_report(enriched)

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_clips": len(enriched),
        "total_views": total_views,
        "total_est_payout_usd": total_payout,
        "avg_views_per_clip": round(total_views / len(enriched)) if enriched else 0,
        "repost_opportunities_count": len(repost_queue),
        "breakout_clips_count": len(breakout_clips),
        "raw_risk_clips": safety_counts.get("raw_risk", 0),
        "tracked_accounts_count": len(accounts_summary),
        "timestamp_bank_count": len(timestamps),
        "platform_totals": platform_totals,
        "platform_posted_counts": platform_posted_counts,
        "format_performance": format_stats,
        "safety_breakdown": safety_counts,
        "repost_queue": repost_queue,
        "breakout_clips": breakout_clips,
        "bounty_summary": bounty_summary,
        "accounts_summary": sorted(accounts_summary.values(), key=lambda x: x["views"], reverse=True),
        "posting_log": posts,
        "timestamps_bank": timestamps,
        "clips": enriched,
    }


def upsert_clip(
    clip_data: dict[str, Any],
    *,
    csv_path: Path = CSV_PATH,
    allow_overlap: bool = False,
) -> tuple[dict[str, str], list[dict[str, str]]]:
    rows = load_clips(csv_path)
    cid = str(clip_data.get("clip_id") or "").strip() or next_clip_id(rows)
    clip_data["clip_id"] = cid
    norm = normalize_clip_row(clip_data)

    overlaps = find_overlaps(
        rows,
        norm["source_vod"],
        _to_float(norm["start_sec"]),
        _to_float(norm["end_sec"]),
        ignore_clip_id=cid,
    )
    if overlaps and not allow_overlap:
        ids = ", ".join(o["clip_id"] for o in overlaps)
        raise ValueError(
            f"Timestamp overlap detected on '{norm['source_vod']}' ({norm['start_sec']}s-{norm['end_sec']}s) "
            f"with existing clip(s): {ids}. Pass --allow-overlap to force."
        )

    replaced = False
    for idx, existing in enumerate(rows):
        if existing["clip_id"] == cid:
            rows[idx] = norm
            replaced = True
            break
    if not replaced:
        rows.append(norm)

    save_clips(rows, csv_path)
    return norm, overlaps


def render_markdown_summary(analytics: dict[str, Any]) -> str:
    lines = [
        f"_Last synced: `{analytics['generated_at']}` — **{analytics['total_clips']} clips** | "
        f"**{analytics['total_views']:,} total views** | "
        f"**{analytics['breakout_clips_count']} breakout alerts** | "
        f"**${analytics['total_est_payout_usd']:,.2f} est. payout** | "
        f"**{analytics['repost_opportunities_count']} repost alerts**_",
        "",
        "| Clip ID | Title | Layout | Safety | YT Shorts | TikTok | IG Reels | X | Total Views | 24h Velocity |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for clip in sorted(analytics["clips"], key=lambda x: x["total_views"], reverse=True):
        vel = f"+{clip['views_delta_recent']:,}" + (" HOT" if clip["is_breakout"] else "")
        lines.append(
            "| `{clip_id}` | {title} | `{layout}` | `{safety}` | {yt:,} | {tt:,} | {ig:,} | {xw:,} | **{tot:,}** | {vel} |".format(
                clip_id=clip["clip_id"],
                title=clip["title"],
                layout=clip["layout_preset"],
                safety=clip["copyright_safety"],
                yt=_to_int(clip["youtube_shorts_views"]),
                tt=_to_int(clip["tiktok_views"]),
                ig=_to_int(clip["instagram_reels_views"]),
                xw=_to_int(clip["x_twitter_views"]),
                tot=clip["total_views"],
                vel=vel,
            )
        )
    return "\n".join(lines)


def sync_outputs(
    *,
    csv_path: Path = CSV_PATH,
    json_path: Path = JSON_PATH,
    readme_path: Path = README_PATH,
    posting_log_path: Path = POSTING_LOG_PATH,
    history_path: Path = HISTORY_PATH,
    timestamps_path: Path = TIMESTAMPS_PATH,
    repost_threshold: int = 25000,
    breakout_delta: int = 15000,
    record_snapshot: bool = False,
) -> dict[str, Any]:
    rows = load_clips(csv_path)
    if record_snapshot:
        record_history_snapshot(rows, history_path=history_path)

    analytics = build_analytics(
        rows,
        repost_threshold=repost_threshold,
        breakout_delta=breakout_delta,
        posting_log=load_posting_log(posting_log_path),
        history_rows=load_history(history_path),
        timestamps_bank=load_timestamps_bank(timestamps_path),
    )

    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(analytics, indent=2) + "\n", encoding="utf-8")

    if readme_path.exists():
        content = readme_path.read_text(encoding="utf-8")
        start_marker = "<!-- MASTER_SHEET:START -->"
        end_marker = "<!-- MASTER_SHEET:END -->"
        if start_marker in content and end_marker in content:
            pre = content.split(start_marker, 1)[0]
            post = content.split(end_marker, 1)[1]
            block = f"{start_marker}\n{render_markdown_summary(analytics)}\n{end_marker}"
            readme_path.write_text(pre + block + post, encoding="utf-8")

    return analytics


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-platform Master Sheet & Agency Ledger for gaming clips.")
    sub = parser.add_subparsers(dest="command", required=True)

    sync_cmd = sub.add_parser("sync", help="Rebuild JSON analytics and README summary from CSV.")
    sync_cmd.add_argument("--repost-threshold", type=int, default=25000)
    sync_cmd.add_argument("--breakout-delta", type=int, default=15000)
    sync_cmd.add_argument("--snapshot", action="store_true", help="Record today's snapshot into data/history.csv.")

    add_cmd = sub.add_parser("add", help="Add or update a clip in the master sheet.")
    add_cmd.add_argument("--clip-id", default="")
    add_cmd.add_argument("--title", required=True)
    add_cmd.add_argument("--source-vod", required=True)
    add_cmd.add_argument("--start", type=float, required=True)
    add_cmd.add_argument("--end", type=float, required=True)
    add_cmd.add_argument("--layout", default="split_cam")
    add_cmd.add_argument("--facecam-corner", default="top_left")
    add_cmd.add_argument("--hook-text", default="")
    add_cmd.add_argument("--hook-variant", default="A")
    add_cmd.add_argument("--safety", default="game_sfx_only", choices=sorted(SAFE_COPYRIGHT_TAGS))
    add_cmd.add_argument("--cpm", type=float, default=1.25)
    add_cmd.add_argument("--output-file", default="")
    add_cmd.add_argument("--allow-overlap", action="store_true")

    upd_cmd = sub.add_parser("update-metrics", help="Update views/status/url for one platform.")
    upd_cmd.add_argument("--clip-id", required=True)
    upd_cmd.add_argument("--platform", required=True, choices=PLATFORMS)
    upd_cmd.add_argument("--status", default="Posted")
    upd_cmd.add_argument("--views", type=int, default=0)
    upd_cmd.add_argument("--url", default="")

    log_cmd = sub.add_parser("log-post", help="Log a post for a specific channel handle & language.")
    log_cmd.add_argument("--clip-id", required=True)
    log_cmd.add_argument("--platform", required=True, choices=PLATFORMS)
    log_cmd.add_argument("--account", required=True, help="Channel handle e.g. @VicePhysicsES")
    log_cmd.add_argument("--language", default="EN")
    log_cmd.add_argument("--status", default="Posted")
    log_cmd.add_argument("--views", type=int, default=0)
    log_cmd.add_argument("--likes", type=int, default=0)
    log_cmd.add_argument("--comments", type=int, default=0)
    log_cmd.add_argument("--url", default="")
    log_cmd.add_argument("--allow-duplicate-account", action="store_true")

    repost_cmd = sub.add_parser("reposts", help="List high-performing clips missing from other platforms.")
    repost_cmd.add_argument("--threshold", type=int, default=25000)

    bounty_cmd = sub.add_parser("bounty-report", help="Export qualified campaign bounty payout report.")
    bounty_cmd.add_argument("--min-views", type=int, default=5000)
    bounty_cmd.add_argument("--min-duration", type=float, default=15.0)
    bounty_cmd.add_argument("--cpm", type=float, default=None)
    bounty_cmd.add_argument("--cap", type=float, default=1000.0)
    bounty_cmd.add_argument("--out", type=Path, default=None)

    sub.add_parser("timestamps", help="List golden moments from the GTA 6 Timestamp Bank.")

    args = parser.parse_args()

    if args.command == "sync":
        analytics = sync_outputs(
            repost_threshold=args.repost_threshold,
            breakout_delta=args.breakout_delta,
            record_snapshot=args.snapshot,
        )
        print(
            f"Synced {analytics['total_clips']} clips | {analytics['total_views']:,} views | "
            f"${analytics['total_est_payout_usd']:,.2f} est. payout | "
            f"{analytics['breakout_clips_count']} breakout | "
            f"{analytics['repost_opportunities_count']} repost alerts"
        )
    elif args.command == "add":
        row, _ = upsert_clip(
            {
                "clip_id": args.clip_id,
                "title": args.title,
                "source_vod": args.source_vod,
                "start_sec": args.start,
                "end_sec": args.end,
                "layout_preset": args.layout,
                "facecam_corner": args.facecam_corner,
                "hook_text": args.hook_text,
                "hook_variant": args.hook_variant,
                "copyright_safety": args.safety,
                "campaign_cpm_usd": args.cpm,
                "output_file": args.output_file,
            },
            allow_overlap=args.allow_overlap,
        )
        analytics = sync_outputs()
        print(f"Saved {row['clip_id']} ({row['title']}) -> total clips: {analytics['total_clips']}")
    elif args.command == "update-metrics":
        rows = load_clips()
        target = next((r for r in rows if r["clip_id"] == args.clip_id), None)
        if not target:
            raise SystemExit(f"Clip ID '{args.clip_id}' not found.")
        target[f"{args.platform}_status"] = args.status
        target[f"{args.platform}_views"] = str(args.views)
        if args.url:
            target[f"{args.platform}_url"] = args.url
        save_clips(rows)
        analytics = sync_outputs(record_snapshot=True)
        print(
            f"Updated {args.clip_id} on {args.platform}: {args.status} ({args.views:,} views). "
            f"Breakouts: {analytics['breakout_clips_count']} | Repost alerts: {analytics['repost_opportunities_count']}"
        )
    elif args.command == "log-post":
        post = log_account_post(
            clip_id=args.clip_id,
            platform=args.platform,
            account_handle=args.account,
            language=args.language,
            status=args.status,
            views=args.views,
            likes=args.likes,
            comments=args.comments,
            url=args.url,
            allow_duplicate_account=args.allow_duplicate_account,
        )
        sync_outputs(record_snapshot=True)
        print(f"Logged {post['post_id']}: {post['clip_id']} -> {post['account_handle']} ({post['platform']}, {post['language']})")
    elif args.command == "reposts":
        analytics = build_analytics(load_clips(), repost_threshold=args.threshold)
        if not analytics["repost_queue"]:
            print("No pending repost opportunities above threshold.")
            return
        for item in analytics["repost_queue"]:
            print(
                f"{item['clip_id']} | {item['title']} | Winner: {item['top_platform']} ({item['top_views']:,}) "
                f"| Post to -> {', '.join(item['pending_platforms'])}"
            )
    elif args.command == "bounty-report":
        analytics = build_analytics(load_clips())
        rep = generate_bounty_report(
            analytics["clips"],
            min_views=args.min_views,
            min_duration=args.min_duration,
            cpm_override=args.cpm,
            cap_per_clip_usd=args.cap,
        )
        lines = [
            f"# Campaign Bounty Proof Report (Min {args.min_views:,} views | Cap ${args.cap:.2f}/clip)",
            f"- Qualifying Clips: **{rep['qualifying_count']}** | Disqualified: **{rep['disqualified_count']}** | Total Payout: **${rep['total_bounty_usd']:,.2f}**",
            "",
            "| Clip ID | Title | Views | Safety | CPM | Payout |",
            "|---|---|---:|---|---:|---:|",
        ]
        for q in rep["qualifying"]:
            lines.append(
                f"| {q['clip_id']} | {q['title']} | {q['total_views']:,} | {q['copyright_safety']} | ${q['cpm_usd']:.2f} | ${q['payout_usd']:.2f} |"
            )
        report_text = "\n".join(lines)
        if args.out:
            args.out.write_text(report_text + "\n", encoding="utf-8")
            print(f"Saved bounty report to {args.out}")
        else:
            print(report_text)
    elif args.command == "timestamps":
        for ts in load_timestamps_bank():
            print(
                f"{ts['id']} | {ts['start_sec']}s-{ts['end_sec']}s | {ts['recommended_layout']} | "
                f"{ts['title']} ({ts['hook_text']})"
            )


if __name__ == "__main__":
    main()
