"""Cross-platform Master Sheet engine for GTA 6 & gaming video clipping."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
CSV_PATH = DATA_DIR / "master_clips.csv"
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
    """Ensure every CSV row contains all expected columns with clean defaults."""
    start_s = round(_to_float(raw.get("start_sec"), 0.0), 2)
    end_s = round(_to_float(raw.get("end_sec"), start_s), 2)
    dur = round(max(0.0, end_s - start_s), 2) if raw.get("duration_sec") in (None, "") else round(_to_float(raw.get("duration_sec"), 0.0), 2)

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
    """Read all clips from master_clips.csv."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [normalize_clip_row(r) for r in reader if r.get("clip_id")]


def save_clips(rows: list[dict[str, Any]], csv_path: Path = CSV_PATH) -> None:
    """Write normalized clip rows to master_clips.csv."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [normalize_clip_row(r) for r in rows]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(normalized)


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
    """Generate the next sequential clip ID (e.g., GTA6-009)."""
    max_num = 0
    for row in rows:
        cid = row.get("clip_id", "")
        if "-" in cid:
            tail = cid.rsplit("-", 1)[-1]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"{prefix}-{max_num + 1:03d}"


def enrich_clip(row: dict[str, str], repost_threshold: int = 25000) -> dict[str, Any]:
    """Compute cross-platform views, estimated campaign payout, and repost targets."""
    platform_views = {p: _to_int(row.get(f"{p}_views"), 0) for p in PLATFORMS}
    platform_status = {p: row.get(f"{p}_status", "Not Posted") for p in PLATFORMS}
    total_views = sum(platform_views.values())
    cpm = _to_float(row.get("campaign_cpm_usd"), 0.0)
    est_payout = round((total_views / 1000.0) * cpm, 2)

    top_platform = max(PLATFORMS, key=lambda p: platform_views[p])
    top_views = platform_views[top_platform]

    pending_platforms = [p for p in PLATFORMS if platform_status[p] in ("Not Posted", "Cut", "Draft")]
    repost_priority = top_views >= repost_threshold and len(pending_platforms) > 0

    return {
        **row,
        "total_views": total_views,
        "est_payout_usd": est_payout,
        "top_platform": top_platform if top_views > 0 else "none",
        "top_views": top_views,
        "pending_platforms": pending_platforms,
        "repost_priority": repost_priority,
    }


def build_analytics(rows: list[dict[str, str]], repost_threshold: int = 25000) -> dict[str, Any]:
    """Compute aggregate KPIs, format performance comparison, and repost queue."""
    enriched = [enrich_clip(r, repost_threshold=repost_threshold) for r in rows]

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

    for fmt, slot in format_stats.items():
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

    total_views = sum(item["total_views"] for item in enriched)
    total_payout = round(sum(item["est_payout_usd"] for item in enriched), 2)

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_clips": len(enriched),
        "total_views": total_views,
        "total_est_payout_usd": total_payout,
        "avg_views_per_clip": round(total_views / len(enriched)) if enriched else 0,
        "repost_opportunities_count": len(repost_queue),
        "raw_risk_clips": safety_counts.get("raw_risk", 0),
        "platform_totals": platform_totals,
        "platform_posted_counts": platform_posted_counts,
        "format_performance": format_stats,
        "safety_breakdown": safety_counts,
        "repost_queue": repost_queue,
        "clips": enriched,
    }


def upsert_clip(
    clip_data: dict[str, Any],
    *,
    csv_path: Path = CSV_PATH,
    allow_overlap: bool = False,
) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Insert or update a clip row in master_clips.csv, checking timestamp collisions first."""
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
    """Build Markdown dashboard table for README.md injection."""
    lines = [
        f"_Last synced: `{analytics['generated_at']}` — **{analytics['total_clips']} clips** | "
        f"**{analytics['total_views']:,} total views** | "
        f"**${analytics['total_est_payout_usd']:,.2f} est. payout** | "
        f"**{analytics['repost_opportunities_count']} repost alerts**_",
        "",
        "| Clip ID | Title | Layout | Safety | YT Shorts | TikTok | IG Reels | X | Total Views |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for clip in sorted(analytics["clips"], key=lambda x: x["total_views"], reverse=True):
        lines.append(
            "| `{clip_id}` | {title} | `{layout}` | `{safety}` | {yt:,} | {tt:,} | {ig:,} | {xw:,} | **{tot:,}** |".format(
                clip_id=clip["clip_id"],
                title=clip["title"],
                layout=clip["layout_preset"],
                safety=clip["copyright_safety"],
                yt=_to_int(clip["youtube_shorts_views"]),
                tt=_to_int(clip["tiktok_views"]),
                ig=_to_int(clip["instagram_reels_views"]),
                xw=_to_int(clip["x_twitter_views"]),
                tot=clip["total_views"],
            )
        )
    return "\n".join(lines)


def sync_outputs(
    *,
    csv_path: Path = CSV_PATH,
    json_path: Path = JSON_PATH,
    readme_path: Path = README_PATH,
    repost_threshold: int = 25000,
) -> dict[str, Any]:
    """Generate master_tracker.json and update README.md from master_clips.csv."""
    rows = load_clips(csv_path)
    analytics = build_analytics(rows, repost_threshold=repost_threshold)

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
    parser = argparse.ArgumentParser(description="Cross-platform Master Sheet manager for gaming clips.")
    sub = parser.add_subparsers(dest="command", required=True)

    sync_cmd = sub.add_parser("sync", help="Rebuild JSON analytics and README summary from CSV.")
    sync_cmd.add_argument("--repost-threshold", type=int, default=25000)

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

    repost_cmd = sub.add_parser("reposts", help="List high-performing clips missing from other platforms.")
    repost_cmd.add_argument("--threshold", type=int, default=25000)

    args = parser.parse_args()

    if args.command == "sync":
        analytics = sync_outputs(repost_threshold=args.repost_threshold)
        print(
            f"Synced {analytics['total_clips']} clips | {analytics['total_views']:,} views | "
            f"${analytics['total_est_payout_usd']:,.2f} est. payout | "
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
        analytics = sync_outputs()
        print(
            f"Updated {args.clip_id} on {args.platform}: {args.status} ({args.views:,} views). "
            f"Repost alerts: {analytics['repost_opportunities_count']}"
        )
    elif args.command == "reposts":
        analytics = build_analytics(load_clips(), repost_threshold=args.threshold)
        if not analytics["repost_queue"]:
            print("No pending repost opportunities above threshold.")
            return
        for item in analytics["repost_queue"]:
            pending = ", ".join(item["pending_platforms"])
            print(
                f"{item['clip_id']} | {item['title']} | Winner: {item['top_platform']} ({item['top_views']:,}) "
                f"| Post to -> {pending}"
            )


if __name__ == "__main__":
    main()
