---
name: gta6-viral-clipper
description: Cut 9:16 vertical GTA 6 / gaming clips in single or batch mode with FFmpeg action-peak detection, URL section ingest, climax-first A/B hooks, BGM/logo/SRT overlays, and multi-account Master Sheet tracking.
---

# GTA 6 Viral Clipper & Cross-Platform Master Sheet Skill

Use this skill when slicing GTA 6 trailers, gameplay stunts, or streamer VODs into Shorts/TikTok/Reels and managing cross-platform accounts, velocity, and bounty payouts.

## Commands
1. **Section-only URL ingest (saves bandwidth, uses optional `yt-dlp`):**
   ```bash
   python gta_clipper.py ingest --url "<VOD_URL>" --start 840 --end 880 --output raw_vods/slice.mp4
   ```
2. **Batch cut top N non-verbal highlights + thumbnails + register:**
   ```bash
   python gta_clipper.py batch --input raw_vods/vod.mp4 --output-dir clips --top-n 8 --layout split_cam --strip-audio --ab-hooks --auto-register
   ```
3. **Single custom cut with Climax-First Hook, Logo, BGM & Subtitles:**
   ```bash
   python gta_clipper.py cut --input vod.mp4 --output clips/out.mp4 --start 18 --end 46 --layout blur_pillarbox --hook-text "WATCH THIS DETAIL" --climax-first --strip-audio --bgm bgm.mp3 --logo logo.png --srt subs.srt --register
   ```
4. **Log multi-account posts, sync live metrics & export bounty invoice:**
   ```bash
   python master_sheet.py log-post --clip-id GTA6-001 --platform tiktok --account "@HandleES" --language ES --views 90000 --url "https://tiktok.com/..."
   python metrics_sync.py
   python master_sheet.py bounty-report --min-views 5000
   ```

## Guardrails
- Always strip copyrighted GTA radio (`--strip-audio`, optionally paired with `--bgm`) before posting to monetized accounts.
- Never bypass timestamp overlap or per-account duplicate errors unless intentionally testing an alternate hook (`--allow-overlap` / `--allow-duplicate-account`).
