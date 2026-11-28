"""GTA 6 & gaming FFmpeg clip cutting engine with batch factory, ingest, A/B hooks, BGM, and subtitles."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from master_sheet import (
    SAFE_COPYRIGHT_TAGS,
    find_overlaps,
    load_clips,
    sync_outputs,
    upsert_clip,
)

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
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise FileNotFoundError(
            "ffmpeg and ffprobe must be installed and available on PATH (or use --dry-run to print commands)."
        )
    return ffmpeg_bin, ffprobe_bin


def _sec_to_hms(seconds: float) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _escape_ffmpeg_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def probe_video(video_path: Path) -> dict[str, Any]:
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


def ingest_section(
    url: str,
    output_path: Path,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Download only a timestamp slice from YouTube/Twitch/Kick via yt-dlp to save bandwidth & storage."""
    ytdlp_bin = "yt-dlp" if dry_run else shutil.which("yt-dlp")
    if not ytdlp_bin:
        raise FileNotFoundError(
            "Optional dependency 'yt-dlp' is required for URL ingestion. Install via: pip install yt-dlp"
        )

    cmd = [
        ytdlp_bin,
        "-f",
        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format",
        "mp4",
        "-o",
        str(output_path),
    ]
    if start_sec is not None and end_sec is not None and end_sec > start_sec:
        cmd.extend(["--download-sections", f"*{_sec_to_hms(start_sec)}-{_sec_to_hms(end_sec)}"])
    cmd.append(url)

    if dry_run:
        return cmd

    output_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp ingest failed ({res.returncode}): {res.stderr[-500:]}")
    return cmd


def detect_action_peaks(
    video_path: Path,
    *,
    top_n: int = 5,
    clip_len: float = 28.0,
    min_gap_sec: float = 20.0,
) -> list[dict[str, Any]]:
    """Scan audio RMS spikes + visual scene cuts with FFmpeg to locate non-verbal action peaks."""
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
                score = max(0.0, 60.0 + db_val)
                buckets[cur_sec] = max(buckets.get(cur_sec, 0.0), score)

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
    duration: float = 28.0,
    facecam_corner: str = "top_left",
    cam_w_ratio: float = 0.24,
    cam_h_ratio: float = 0.26,
    hook_text: str = "",
    logo_input_idx: int | None = None,
    srt_path: Path | None = None,
    climax_first: bool = False,
    climax_len: float = 1.8,
) -> tuple[str, str]:
    """Build deterministic 1080x1920 FFmpeg filter_complex graph and return (graph, video_out_label)."""
    if layout not in LAYOUT_PRESETS:
        raise ValueError(f"Unknown layout '{layout}'. Choose from: {', '.join(LAYOUT_PRESETS)}")
    if facecam_corner not in FACECAM_COORDS:
        raise ValueError(f"Unknown facecam_corner '{facecam_corner}'.")

    cx, cy = FACECAM_COORDS[facecam_corner]
    stages: list[str] = []

    if layout == "split_cam":
        cam_crop = f"crop=iw*{cam_w_ratio}:ih*{cam_h_ratio}:{cx}:{cy}"
        stages.append(
            f"[0:v]split=2[cam_src][game_src];"
            f"[cam_src]{cam_crop},scale=1080:672:force_original_aspect_ratio=increase,crop=1080:672,setsar=1[cam_v];"
            f"[game_src]scale=1080:1248:force_original_aspect_ratio=increase,crop=1080:1248,setsar=1[game_v];"
            f"[cam_v][game_v]vstack=inputs=2[stacked]"
        )
    elif layout == "blur_pillarbox":
        stages.append(
            "[0:v]split=2[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:4,eq=brightness=-0.06[bg_blur];"
            "[fg]scale=1080:-2:force_original_aspect_ratio=decrease[fg_scaled];"
            "[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,setsar=1[stacked]"
        )
    elif layout == "action_focus":
        stages.append(
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[stacked]"
        )
    else:
        stages.append(
            "[0:v]scale=1200:2134:force_original_aspect_ratio=increase,"
            "crop=1080:1920,eq=contrast=1.04:saturation=1.08,setsar=1[stacked]"
        )

    cur = "[stacked]"

    if climax_first and duration >= 4.0:
        teaser_dur = min(climax_len, max(1.0, duration * 0.25))
        teaser_start = round(max(0.0, duration - teaser_dur - 0.5), 2)
        stages.append(
            f"{cur}split=2[c_pre][c_main];"
            f"[c_pre]trim=start={teaser_start}:duration={teaser_dur},setpts=PTS-STARTPTS[pre_v];"
            f"[c_main]setpts=PTS-STARTPTS[main_v];"
            f"[pre_v][main_v]concat=n=2:v=1:a=0[v_clim]"
        )
        cur = "[v_clim]"

    if logo_input_idx is not None:
        stages.append(
            f"[{logo_input_idx}:v]scale=160:-1[logo_s];"
            f"{cur}[logo_s]overlay=W-w-36:145[v_logo]"
        )
        cur = "[v_logo]"

    if srt_path is not None:
        esc_srt = _escape_ffmpeg_path(srt_path)
        style = "Alignment=2,MarginV=340,FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2"
        stages.append(f"{cur}subtitles='{esc_srt}':force_style='{style}'[v_srt]")
        cur = "[v_srt]"

    if hook_text.strip():
        safe_txt = (
            hook_text.strip()
            .replace("\\", "\\\\")
            .replace(":", "\\:")
            .replace("'", "\\'")
        )
        stages.append(
            f"{cur}drawbox=x=90:y=155:w=900:h=84:color=black@0.72:t=fill,"
            f"drawtext=text='{safe_txt}':fontcolor=white:fontsize=38:x=(w-text_w)/2:y=178[vout]"
        )
    else:
        stages.append(f"{cur}copy[vout]")

    return ";".join(stages), "[vout]"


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
    logo_path: Path | None = None,
    bgm_path: Path | None = None,
    bgm_volume: float = 0.25,
    srt_path: Path | None = None,
    climax_first: bool = False,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    if end_sec <= start_sec:
        raise ValueError(f"end_sec ({end_sec}) must be greater than start_sec ({start_sec}).")

    duration = round(end_sec - start_sec, 3)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        str(start_sec),
        "-t",
        str(duration),
        "-i",
        str(input_path),
    ]

    next_idx = 1
    logo_idx: int | None = None
    if logo_path is not None:
        cmd.extend(["-i", str(logo_path)])
        logo_idx = next_idx
        next_idx += 1

    bgm_idx: int | None = None
    if bgm_path is not None:
        cmd.extend(["-stream_loop", "-1", "-t", str(duration), "-i", str(bgm_path)])
        bgm_idx = next_idx
        next_idx += 1

    filter_graph, v_out = build_filter_complex(
        layout,
        duration=duration,
        facecam_corner=facecam_corner,
        hook_text=hook_text,
        logo_input_idx=logo_idx,
        srt_path=srt_path,
        climax_first=climax_first,
    )

    audio_map: list[str] = []
    if bgm_idx is not None and strip_audio:
        filter_graph += f";[{bgm_idx}:a]volume={bgm_volume},loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        audio_map = ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    elif bgm_idx is not None:
        filter_graph += (
            f";[{bgm_idx}:a]volume={bgm_volume}[bgm_duck];"
            f"[0:a][bgm_duck]amix=inputs=2:duration=first:dropout_transition=2,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
        audio_map = ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    elif strip_audio:
        audio_map = ["-an"]
    else:
        audio_map = ["-map", "0:a?"]
        if normalize_audio:
            audio_map.extend(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"])
        audio_map.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.extend(["-filter_complex", filter_graph, "-map", v_out])
    cmd.extend(audio_map)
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


def export_thumbnail(video_path: Path, thumb_path: Path, *, offset_sec: float = 0.5) -> None:
    ffmpeg_bin, _ = check_ffmpeg_tools()
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-ss",
            str(offset_sec),
            "-i",
            str(video_path),
            "-vframes",
            "1",
            "-q:v",
            "2",
            str(thumb_path),
        ],
        capture_output=True,
        check=True,
    )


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
    logo_path: Path | None = None,
    bgm_path: Path | None = None,
    bgm_volume: float = 0.25,
    srt_path: Path | None = None,
    climax_first: bool = False,
    dry_run: bool = False,
) -> list[str]:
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
        logo_path=logo_path,
        bgm_path=bgm_path,
        bgm_volume=bgm_volume,
        srt_path=srt_path,
        climax_first=climax_first,
        ffmpeg_bin=ffmpeg_bin,
    )
    if dry_run:
        return cmd

    output_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 and hook_text.strip():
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
            logo_path=logo_path,
            bgm_path=bgm_path,
            bgm_volume=bgm_volume,
            srt_path=srt_path,
            climax_first=climax_first,
            ffmpeg_bin=ffmpeg_bin,
        )
        res = subprocess.run(fallback_cmd, capture_output=True, text=True)
        if res.returncode == 0:
            return fallback_cmd
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({res.returncode}): {res.stderr[-600:]}")
    return cmd


def run_batch(
    input_path: Path,
    output_dir: Path,
    *,
    top_n: int = 5,
    clip_len: float = 28.0,
    layout: str = "split_cam",
    facecam_corner: str = "top_left",
    strip_audio: bool = False,
    logo_path: Path | None = None,
    bgm_path: Path | None = None,
    ab_hooks: bool = False,
    auto_register: bool = True,
    allow_overlap: bool = False,
) -> list[dict[str, Any]]:
    """Detect top N peaks, skip previously clipped timestamps, batch-render vertical MP4 + JPG thumbnails."""
    peaks = detect_action_peaks(input_path, top_n=top_n * 2, clip_len=clip_len)
    existing = load_clips()
    created: list[dict[str, Any]] = []
    output_dir.mkdir(parents=True, exist_ok=True)

    for idx, peak in enumerate(peaks, start=1):
        if len(created) >= top_n:
            break
        if not allow_overlap and find_overlaps(existing, input_path.name, peak["start_sec"], peak["end_sec"]):
            continue

        stem = f"{input_path.stem}_peak{idx:02d}"
        out_mp4 = output_dir / f"{stem}.mp4"
        cut_clip(
            input_path,
            out_mp4,
            start_sec=peak["start_sec"],
            end_sec=peak["end_sec"],
            layout=layout,
            facecam_corner=facecam_corner,
            strip_audio=strip_audio,
            logo_path=logo_path,
            bgm_path=bgm_path,
            climax_first=False,
        )
        thumb = output_dir / f"{stem}_thumb.jpg"
        export_thumbnail(out_mp4, thumb)

        variants = [("A", out_mp4, False)]
        if ab_hooks:
            out_b = output_dir / f"{stem}_hookB_climax.mp4"
            cut_clip(
                input_path,
                out_b,
                start_sec=peak["start_sec"],
                end_sec=peak["end_sec"],
                layout=layout,
                facecam_corner=facecam_corner,
                strip_audio=strip_audio,
                logo_path=logo_path,
                bgm_path=bgm_path,
                climax_first=True,
            )
            variants.append(("B", out_b, True))

        if auto_register:
            safety = (
                "licensed_bgm"
                if bgm_path is not None and strip_audio
                else ("radio_stripped" if strip_audio else "game_sfx_only")
            )
            for h_var, v_path, _ in variants:
                row, _ = upsert_clip(
                    {
                        "title": f"{input_path.stem} Peak #{idx:02d} (Hook {h_var})",
                        "source_vod": input_path.name,
                        "start_sec": peak["start_sec"],
                        "end_sec": peak["end_sec"],
                        "layout_preset": layout,
                        "facecam_corner": facecam_corner,
                        "hook_variant": h_var,
                        "copyright_safety": safety,
                        "output_file": str(v_path),
                    },
                    allow_overlap=(h_var == "B" or allow_overlap),
                )
                existing.append(row)
                created.append({"clip_id": row["clip_id"], "file": str(v_path), "thumb": str(thumb), **peak})
        else:
            created.append({"file": str(out_mp4), "thumb": str(thumb), **peak})

    if auto_register and created:
        sync_outputs()
    return created


def transcribe_to_srt(video_path: Path, srt_out: Path, *, model_size: str = "base") -> Path:
    """Optional local faster-whisper transcription helper for pop gaming captions."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "Optional package 'faster-whisper' is not installed. Run: pip install faster-whisper"
        ) from exc

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(video_path), word_timestamps=False)
    lines: list[str] = []
    for i, seg in enumerate(segments, start=1):
        s_t = f"00:{int(seg.start // 60):02d}:{int(seg.start % 60):02d},{int((seg.start % 1) * 1000):03d}"
        e_t = f"00:{int(seg.end // 60):02d}:{int(seg.end % 60):02d},{int((seg.end % 1) * 1000):03d}"
        lines.extend([str(i), f"{s_t} --> {e_t}", seg.text.strip(), ""])
    srt_out.parent.mkdir(parents=True, exist_ok=True)
    srt_out.write_text("\n".join(lines), encoding="utf-8")
    return srt_out


def main() -> None:
    parser = argparse.ArgumentParser(description="GTA 6 & Gaming 9:16 FFmpeg Clip Factory.")
    sub = parser.add_subparsers(dest="command", required=True)

    ing = sub.add_parser("ingest", help="Download only a timestamp section via optional yt-dlp.")
    ing.add_argument("--url", required=True)
    ing.add_argument("--output", required=True, type=Path)
    ing.add_argument("--start", type=float, default=None)
    ing.add_argument("--end", type=float, default=None)
    ing.add_argument("--dry-run", action="store_true")

    pk = sub.add_parser("detect-peaks", help="Detect top non-verbal audio spikes + scene cuts in a VOD.")
    pk.add_argument("--input", required=True, type=Path)
    pk.add_argument("--top-n", type=int, default=5)
    pk.add_argument("--clip-len", type=float, default=28.0)

    ct = sub.add_parser("cut", help="Cut & format vertical 1080x1920 gaming clip(s).")
    ct.add_argument("--input", required=True, type=Path)
    ct.add_argument("--output", required=True, type=Path)
    ct.add_argument("--start", required=True, type=float)
    ct.add_argument("--end", required=True, type=float)
    ct.add_argument("--layout", default="split_cam", choices=list(LAYOUT_PRESETS))
    ct.add_argument("--facecam-corner", default="top_left", choices=list(FACECAM_COORDS))
    ct.add_argument("--hook-text", default="")
    ct.add_argument("--strip-audio", action="store_true")
    ct.add_argument("--no-loudnorm", action="store_true")
    ct.add_argument("--logo", type=Path, default=None)
    ct.add_argument("--bgm", type=Path, default=None)
    ct.add_argument("--bgm-vol", type=float, default=0.25)
    ct.add_argument("--srt", type=Path, default=None)
    ct.add_argument("--climax-first", action="store_true")
    ct.add_argument("--ab-hooks", action="store_true", help="Render both Hook A and Climax-First Hook B variants.")
    ct.add_argument("--dry-run", action="store_true")
    ct.add_argument("--register", action="store_true")
    ct.add_argument("--title", default="")
    ct.add_argument("--source-vod", default="")
    ct.add_argument("--hook-variant", default="A")
    ct.add_argument("--safety", default="game_sfx_only", choices=sorted(SAFE_COPYRIGHT_TAGS))
    ct.add_argument("--cpm", type=float, default=1.25)
    ct.add_argument("--allow-overlap", action="store_true")

    bt = sub.add_parser("batch", help="Auto-detect peaks and batch-render multiple vertical clips + thumbnails.")
    bt.add_argument("--input", required=True, type=Path)
    bt.add_argument("--output-dir", default=Path("clips"), type=Path)
    bt.add_argument("--top-n", type=int, default=5)
    bt.add_argument("--clip-len", type=float, default=28.0)
    bt.add_argument("--layout", default="split_cam", choices=list(LAYOUT_PRESETS))
    bt.add_argument("--facecam-corner", default="top_left", choices=list(FACECAM_COORDS))
    bt.add_argument("--strip-audio", action="store_true")
    bt.add_argument("--logo", type=Path, default=None)
    bt.add_argument("--bgm", type=Path, default=None)
    bt.add_argument("--ab-hooks", action="store_true")
    bt.add_argument("--auto-register", action="store_true")
    bt.add_argument("--allow-overlap", action="store_true")

    tr = sub.add_parser("transcribe", help="Generate SRT subtitles locally using optional faster-whisper.")
    tr.add_argument("--input", required=True, type=Path)
    tr.add_argument("--output", required=True, type=Path)
    tr.add_argument("--model", default="base")

    args = parser.parse_args()

    if args.command == "ingest":
        cmd = ingest_section(args.url, args.output, start_sec=args.start, end_sec=args.end, dry_run=args.dry_run)
        print("Ingest command:", " ".join(cmd))
    elif args.command == "detect-peaks":
        print(json.dumps(detect_action_peaks(args.input, top_n=args.top_n, clip_len=args.clip_len), indent=2))
    elif args.command == "cut":
        jobs = [("A", args.output, args.climax_first)]
        if args.ab_hooks:
            b_path = args.output.with_stem(f"{args.output.stem}_hookB_climax")
            jobs = [("A", args.output, False), ("B", b_path, True)]

        for h_var, out_p, is_climax in jobs:
            cmd = cut_clip(
                args.input,
                out_p,
                start_sec=args.start,
                end_sec=args.end,
                layout=args.layout,
                facecam_corner=args.facecam_corner,
                hook_text=args.hook_text,
                strip_audio=args.strip_audio,
                normalize_audio=not args.no_loudnorm,
                logo_path=args.logo,
                bgm_path=args.bgm,
                bgm_volume=args.bgm_vol,
                srt_path=args.srt,
                climax_first=is_climax,
                dry_run=args.dry_run,
            )
            print(f"[{h_var}] FFmpeg command:", " ".join(cmd))
            if args.register and not args.dry_run:
                safety = (
                    "licensed_bgm"
                    if args.bgm is not None and args.strip_audio
                    else ("radio_stripped" if args.strip_audio and args.safety == "game_sfx_only" else args.safety)
                )
                row, _ = upsert_clip(
                    {
                        "title": (args.title or args.output.stem.replace("_", " ")) + (f" (Hook {h_var})" if args.ab_hooks else ""),
                        "source_vod": args.source_vod or args.input.name,
                        "start_sec": args.start,
                        "end_sec": args.end,
                        "layout_preset": args.layout,
                        "facecam_corner": args.facecam_corner,
                        "hook_text": args.hook_text,
                        "hook_variant": h_var if args.ab_hooks else args.hook_variant,
                        "copyright_safety": safety,
                        "campaign_cpm_usd": args.cpm,
                        "output_file": str(out_p),
                    },
                    allow_overlap=(h_var == "B" or args.allow_overlap),
                )
                sync_outputs()
                print(f"Registered clip {row['clip_id']} in Master Sheet.")
    elif args.command == "batch":
        created = run_batch(
            args.input,
            args.output_dir,
            top_n=args.top_n,
            clip_len=args.clip_len,
            layout=args.layout,
            facecam_corner=args.facecam_corner,
            strip_audio=args.strip_audio,
            logo_path=args.logo,
            bgm_path=args.bgm,
            ab_hooks=args.ab_hooks,
            auto_register=args.auto_register,
            allow_overlap=args.allow_overlap,
        )
        print(json.dumps(created, indent=2))
    elif args.command == "transcribe":
        out = transcribe_to_srt(args.input, args.output, model_size=args.model)
        print(f"Saved SRT captions to {out}")


if __name__ == "__main__":
    main()
