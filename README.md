# GTA 6 Clip Factory & Cross-Platform Master Sheet

An open-source **FFmpeg 9:16 gaming clipper + Cross-Platform Master Sheet** built specifically for **GTA 6**, FiveM/RP highlights, and streamer reaction VODs—solving the 6 major market gaps where podcast-first AI tools (OpusClip, Klap, CapCut) fall short.

---

## Live Master Sheet Snapshot

<!-- MASTER_SHEET:START -->
_Last synced: `2026-11-28T11:17:06Z` — **2 clips** | **180,000 total views** | **$360.00 est. payout** | **1 repost alerts**_

| Clip ID | Title | Layout | Safety | YT Shorts | TikTok | IG Reels | X | Total Views |
|---|---|---|---|---:|---:|---:|---:|---:|
| `GTA6-101` | Vice City Stunt | `split_cam` | `game_sfx_only` | 0 | 180,000 | 0 | 0 | **180,000** |
| `GTA6-102` | Different VOD Cut | `split_cam` | `raw_risk` | 0 | 0 | 0 | 0 | **0** |
<!-- MASTER_SHEET:END -->

---

## Why Existing Clippers Miss on GTA 6 (What We Built Instead)

Read the full breakdown in [deep_analysis.md](deep_analysis.md):

1. **Audio-Spike + Scene-Cut Peak Finder (`gta_clipper.py detect-peaks`):** Finds silent car chases, crashes, and physics chaos—unlike transcript-only AI tools that skip silent gameplay.
2. **Gaming-Native 9:16 Presets (`split_cam`, `blur_pillarbox`, `action_focus`, `cinematic_zoom`):** Protects the GTA minimap, subtitles, wanted stars, and streamer facecam corners (`top_left`, `top_right`, `bottom_left`, `bottom_right`).
3. **Live Platform Safe-Zone Blueprint (`index.html`):** Visualizes TikTok, YouTube Shorts, and Instagram Reels dead-zones before exporting so UI buttons never hide captions.
4. **Anti-Reused-Content & GTA Radio Content-ID Guard:** Applies loudness normalization (`loudnorm`), optional `--strip-audio` (`radio_stripped`), hook banner bar, and mandatory `copyright_safety` tracking.
5. **Timestamp Collision Detector (`master_sheet.py`):** Prevents cutting/uploading overlapping timestamps from the same VOD across multiple accounts.
6. **Cross-Platform Master Sheet + Repost Opportunity Radar:** Tracks **YouTube Shorts, TikTok, Instagram Reels, X, Kick/Snap** side-by-side, calculates campaign CPM earnings, and automatically alerts you when a viral TikTok hasn't been posted to Reels or Shorts yet.

---

## Quick Start

### 1. Find Top Non-Verbal Action Peaks in a VOD
```bash
python gta_clipper.py detect-peaks --input raw_vod.mp4 --top-n 5 --clip-len 28
```

### 2. Cut a Vertical 1080x1920 Clip & Log to Master Sheet
```bash
python gta_clipper.py cut \
  --input raw_vod.mp4 \
  --output clips/gta6_bridge.mp4 \
  --start 18 --end 46 \
  --layout split_cam \
  --facecam-corner top_left \
  --hook-text "ROCKSTAR HID THIS DETAIL" \
  --strip-audio \
  --register \
  --title "Leonida Bridge Detail"
```
*(Add `--dry-run` to preview the exact FFmpeg command without encoding.)*

### 3. Update Platform Metrics & Spot Repost Winners
```bash
python master_sheet.py update-metrics --clip-id GTA6-002 --platform instagram_reels --status Posted --views 95000 --url "https://instagram.com/reel/..."
python master_sheet.py reposts
```

### 4. Open the Interactive Command Center
Serve locally (or publish via GitHub Pages):
```bash
python -m http.server 8000
# Open http://localhost:8000
```

---

## AI Agent Integration (Antigravity & Claude Code)
Copy `skills/gta6-viral-clipper/SKILL.md` into your agent skills folder (`~/.gemini/antigravity/skills/` or `~/.claude/skills/`) to let your AI agent detect action peaks, cut FFmpeg clips, and update the Master Sheet automatically.

---

## Run Tests
```bash
python master_sheet.py sync
python -m unittest discover -s tests -v
```
