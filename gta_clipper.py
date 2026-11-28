"""GTA 6 & gaming FFmpeg clip cutting engine with action-peak detection and vertical presets."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from master_sheet import SAFE_COPYRIGHT_TAGS, sync_outputs, upsert_clip

LAYOUT_PRESETS = {
    "split_cam": "Top 35% zoomed streamer webcam + bottom 65% clean gameplay (best for streamer reactions)",
    "action_focus": "Full 9:16 dynamic center punch-in (best for chases, shootouts, stunts)",
    "blur_pillarbox": "Blurred 9:16 backdrop + full 16:9 sharp game center (keeps HUD, minimap & subtitles 100%)",
    "cinematic_zoom": "1.08x zoomed vertical action + audio loudness normalization (anti-reused-content layer)",
}

FACECAM_COORDS = {
    "top_left": ("0", "0"),
    "top_right": ("iw-w", "0"),
    "bottom_left": ("0", "ih-h"),
    "bottom_right": ("iw-w", "ih-h"),
}


def check_ffmpeg_tools() -> tuple[str, str]:
    """Return resolved paths for ffmpeg and ffprobe, raising clearly if missing."""
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise FileNotFoundError(
            "ffmpeg and ffprobe must be installed and available on PATH (or use --dry-run to print commands)."
        )
    return ffmpeg_bin, ffprobe_bin


def probe_video(video_path: Path) -> dict[str, Any]:
    """Inspect duration, width, height, and audio presence with ffprobe."""
    _, ffprobe_bin = check_ffmpeg_tools()
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    payload = json.loads(res.stdout)
    video_stream = next((s for s in payload.get("streams", []) if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in payload.get("streams", []) if s.get("codec_type") == "audio"), None)
    duration = float(payload.get("format", {}).get("duration") or video_stream.get("duration") or 0.0)
    return {
        "duration": round(duration, 2),
        "width": int(video_stream.get("width") or 1920),
        "height": int(video_stream.get("height") or 1080),
        "has_audio": audio_stream is not None,
    }


def detect_action_peaks(
    video_path: Path,
    *,
    top_n: int = 5,
    clip_len: float = 28.0,
    min_gap_sec: float = 20.0,
) -> list[dict[str, Any]]:
    """Scan audio RMS spikes + scene cuts with FFmpeg to locate non-verbal action peaks."""
    ffmpeg_bin, _ = check_ffmpeg_tools()
    info = probe_video(video_path)
    duration = info["duration"]
    if duration <= 0:
        return []

    buckets: dict[int, float] = {}

    if info["has_audio"]:
        audio_cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(video_path),
            "-af",
            "asetnsamples=44100,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
            "-vn",
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(audio_cmd, capture_output=True, text=True, check=False)
        cur_sec = 0
        for line in res.stdout.splitlines():
            ts_match = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
            if ts_match:
                cur_sec = int(float(ts_match.group(1)))
            rms_match = re.search(r"RMS_level=(-?[0-9]+(?:\.[0-9]+)?|-inf)", line)
            if rms_match:
                raw_db = rms_match.group(1)
                db_val = -90.0 if raw_db == "-inf" else float(raw_db)
                # Map [-60 dB, 0 dB] to [0, 60]
                score = max(0.0, 60.0 + db_val)
                buckets[cur_sec] = max(buckets.get(cur_sec, 0.0), score)

    # Also score visual scene transitions so silent stunts/explosions rank cleanly
    scene_cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-i",
        str(video_path),
        "-vf",
        "select='gt(scene,0.28)',showinfo",
        "-an",
        "-f",
        "null",
        "-",
    ]
    scene_res = subprocess.run(scene_cmd, capture_output=True, text=True, check=False)
    for line in scene_res.stderr.splitlines():
        ts_match = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
        if ts_match:
            sec = int(float(ts_match.group(1)))
            buckets[sec] = buckets.get(sec, 0.0) + 18.0

    # Fallback grid if silent constant video
    if not buckets:
        step = max(clip_len, duration / max(1, top_n))
        t = 0.0
        idx = 1
        while t < duration and len(buckets) < top_n:
            buckets[int(t)] = 10.0 / idx
            t += step
            idx += 1

    ranked = sorted(buckets.items(), key=lambda kv: kv[1], reverse=True)
    peaks: list[dict[str, Any]] = []
    half_pre = min(6.0, clip_len * 0.25)

    for sec, score in ranked:
        if any(abs(sec - p["peak_sec"]) < min_gap_sec for p in peaks):
            continue
        start_sec = round(max(0.0, sec - half_pre), 2)
        end_sec = round(min(duration, start_sec + clip_len), 2)
        if end_sec - start_sec < 2.0 and duration >= 2.0:
            start_sec = max(0.0, round(end_sec - min(clip_len, duration), 2))
        peaks.append(
            {
                "peak_sec": sec,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "score": round(score, 2),
            }
        )
        if len(peaks) >= top_n:
            break

    return sorted(peaks, key=lambda p: p["start_sec"])


def build_filter_complex(
    layout: str,
    *,
    facecam_corner: str = "top_left",
    cam_w_ratio: float = 0.24,
    cam_h_ratio: float = 0.26,
    hook_text: str = "",
) -> str:
    """Build deterministic 1080x1920 FFmpeg filter_complex graph for a gaming layout preset."""
    if layout not in LAYOUT_PRESETS:
        raise ValueError(f"Unknown layout '{layout}'. Choose from: {', '.join(LAYOUT_PRESETS)}")
    if facecam_corner not in FACECAM_COORDS:
        raise ValueError(f"Unknown facecam_corner '{facecam_corner}'.")

    cx, cy = FACECAM_COORDS[facecam_corner]
    base_tag = "[vout]"

    if layout == "split_cam":
        cam_crop = f"crop=iw*{cam_w_ratio}:ih*{cam_h_ratio}:{cx}:{cy}"
        graph = (
            f"[0:v]split=2[cam_src][game_src];"
            f"[cam_src]{cam_crop},scale=1080:672:force_original_aspect_ratio=increase,crop=1080:672,setsar=1[cam_v];"
            f"[game_src]scale=1080:1248:force_original_aspect_ratio=increase,crop=1080:1248,setsar=1[game_v];"
            f"[cam_v][game_v]vstack=inputs=2[stacked]"
        )
        out_in = "[stacked]"
    elif layout == "blur_pillarbox":
        graph = (
            "[0:v]split=2[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:4,eq=brightness=-0.06[bg_blur];"
            "[fg]scale=1080:-2:force_original_aspect_ratio=decrease[fg_scaled];"
            "[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,setsar=1[stacked]"
        )
        out_in = "[stacked]"
    elif layout == "action_focus":
        graph = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,setsar=1[stacked]"
        )
        out_in = "[stacked]"
    else:  # cinematic_zoom
        graph = (
            "[0:v]scale=1200:2134:force_original_aspect_ratio=increase,"
            "crop=1080:1920,eq=contrast=1.04:saturation=1.08,setsar=1[stacked]"
        )
        out_in = "[stacked]"

    # Add an optional top safe-zone hook pill bar (fits inside TikTok/Shorts safe zone y=160..240)
    if hook_text.strip():
        safe_txt = (
            hook_text.strip()
            .replace("\\", "\\\\")
            .replace(":", "\\:")
            .replace("'", "\\'")
        )
        graph += (
            f";{out_in}drawbox=x=90:y=155:w=900:h=84:color=black@0.72:t=fill,"
            f"drawtext=text='{safe_txt}':fontcolor=white:fontsize=38:x=(w-text_w)/2:y=178{base_tag}"
        )
    else:
        graph += f";{out_in}copy{base_tag}"

    return graph


def build_ffmpeg_command(
    input_path: Path,
    output_path: Path,
    *,
    start_sec: float,
    end_sec: float,
    layout: str = "split_cam",
    facecam_corner: str = "top_left",
    hook_text: str = "",
    strip_audio: bool = False,
    normalize_audio: bool = True,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Assemble the full FFmpeg command for cutting and transforming one 9:16 vertical clip."""
    if end_sec <= start_sec:
        raise ValueError(f"end_sec ({end_sec}) must be greater than start_sec ({start_sec}).")

    duration = round(end_sec - start_sec, 3)
    filter_graph = build_filter_complex(
        layout,
        facecam_corner=facecam_corner,
        hook_text=hook_text,
    )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        str(start_sec),
        "-t",
        str(duration),
        "-i",
        str(input_path),
        "-filter_complex",
        filter_graph,
        "-map",
        "[vout]",
    ]

    if strip_audio:
        cmd.append("-an")
    else:
        cmd.extend(["-map", "0:a?"])
        if normalize_audio:
            cmd.extend(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"])
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return cmd


def cut_clip(
    input_path: Path,
    output_path: Path,
    *,
    start_sec: float,
    end_sec: float,
    layout: str = "split_cam",
    facecam_corner: str = "top_left",
    hook_text: str = "",
    strip_audio: bool = False,
    normalize_audio: bool = True,
    dry_run: bool = False,
) -> list[str]:
    """Execute (or print in dry-run mode) the vertical FFmpeg clip render."""
    ffmpeg_bin = "ffmpeg" if dry_run else check_ffmpeg_tools()[0]
    cmd = build_ffmpeg_command(
        input_path,
        output_path,
        start_sec=start_sec,
        end_sec=end_sec,
        layout=layout,
        facecam_corner=facecam_corner,
        hook_text=hook_text,
        strip_audio=strip_audio,
        normalize_audio=normalize_audio,
        ffmpeg_bin=ffmpeg_bin,
    )
    if dry_run:
        return cmd

    output_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 and hook_text.strip():
        # Retry cleanly without drawtext if Windows build lacks fontconfig default font
        fallback_cmd = build_ffmpeg_command(
            input_path,
            output_path,
            start_sec=start_sec,
            end_sec=end_sec,
            layout=layout,
            facecam_corner=facecam_corner,
            hook_text="",
            strip_audio=strip_audio,
            normalize_audio=normalize_audio,
            ffmpeg_bin=ffmpeg_bin,
        )
        res = subprocess.run(fallback_cmd, capture_output=True, text=True)
        if res.returncode == 0:
            return fallback_cmd
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({res.returncode}): {res.stderr[-600:]}")
    return cmd


def main() -> None:
    parser = argparse.ArgumentParser(description="GTA 6 & Gaming 9:16 FFmpeg Clip Factory.")
    sub = parser.add_subparsers(dest="command", required=True)

    pk = sub.add_parser("detect-peaks", help="Detect top non-verbal audio spikes + scene cuts in a VOD.")
    pk.add_argument("--input", required=True, type=Path)
    pk.add_argument("--top-n", type=int, default=5)
    pk.add_argument("--clip-len", type=float, default=28.0)

    ct = sub.add_parser("cut", help="Cut & format one 1080x1920 vertical gaming clip.")
    ct.add_argument("--input", required=True, type=Path)
    ct.add_argument("--output", required=True, type=Path)
    ct.add_argument("--start", required=True, type=float)
    ct.add_argument("--end", required=True, type=float)
    ct.add_argument("--layout", default="split_cam", choices=list(LAYOUT_PRESETS))
    ct.add_argument("--facecam-corner", default="top_left", choices=list(FACECAM_COORDS))
    ct.add_argument("--hook-text", default="")
    ct.add_argument("--strip-audio", action="store_true", help="Strip game radio audio to prevent Content-ID claims.")
    ct.add_argument("--no-loudnorm", action="store_true")
    ct.add_argument("--dry-run", action="store_true")
    ct.add_argument("--register", action="store_true", help="Log the cut clip into data/master_clips.csv automatically.")
    ct.add_argument("--title", default="")
    ct.add_argument("--source-vod", default="")
    ct.add_argument("--hook-variant", default="A")
    ct.add_argument("--safety", default="game_sfx_only", choices=sorted(SAFE_COPYRIGHT_TAGS))
    ct.add_argument("--cpm", type=float, default=1.25)
    ct.add_argument("--allow-overlap", action="store_true")

    args = parser.parse_args()

    if args.command == "detect-peaks":
        peaks = detect_action_peaks(args.input, top_n=args.top_n, clip_len=args.clip_len)
        print(json.dumps(peaks, indent=2))
    elif args.command == "cut":
        cmd = cut_clip(
            args.input,
            args.output,
            start_sec=args.start,
            end_sec=args.end,
            layout=args.layout,
            facecam_corner=args.facecam_corner,
            hook_text=args.hook_text,
            strip_audio=args.strip_audio,
            normalize_audio=not args.no_loudnorm,
            dry_run=args.dry_run,
        )
        print("FFmpeg command:", " ".join(cmd))
        if args.register:
            safety = "radio_stripped" if args.strip_audio and args.safety == "game_sfx_only" else args.safety
            row, _ = upsert_clip(
                {
                    "title": args.title or args.output.stem.replace("_", " ").replace("-", " "),
                    "source_vod": args.source_vod or args.input.name,
                    "start_sec": args.start,
                    "end_sec": args.end,
                    "layout_preset": args.layout,
                    "facecam_corner": args.facecam_corner,
                    "hook_text": args.hook_text,
                    "hook_variant": args.hook_variant,
                    "copyright_safety": safety,
                    "campaign_cpm_usd": args.cpm,
                    "output_file": str(args.output),
                },
                allow_overlap=args.allow_overlap,
            )
            sync_outputs()
            print(f"Registered clip {row['clip_id']} in Master Sheet.")


if __name__ == "__main__":
    main()
