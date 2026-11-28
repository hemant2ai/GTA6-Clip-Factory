---
name: gta6-viral-clipper
description: Cut 9:16 vertical GTA 6 / gaming clips with local FFmpeg action-peak detection, preserve HUD/facecams, strip Content-ID radio audio, and track multi-platform performance in Master Sheet CSV/JSON.
---

# GTA 6 Viral Clipper & Cross-Platform Master Sheet Skill

Use this skill when the user wants to slice GTA 6 trailers, gameplay stunts, or streamer VODs into Shorts/TikTok/Reels and log/track performance across platforms.

## Workflow
1. **Detect non-verbal highlights (optional for long VODs):**
   ```bash
   python gta_clipper.py detect-peaks --input "<SOURCE_MP4>" --top-n 5 --clip-len 28
   ```
2. **Choose the right 9:16 preset (`--layout`):**
   - `split_cam` — Streamer facecam (`--facecam-corner top_left|top_right|bottom_left|bottom_right`) on top 35%, gameplay on bottom 65%.
   - `blur_pillarbox` — Preserves 100% of 16:9 minimap, wanted stars, and subtitles.
   - `action_focus` — Full 9:16 action center crop.
   - `cinematic_zoom` — Subtle 1.08x push-in + loudness normalization (`loudnorm`).
3. **Cut + Register into the Master Sheet with Collision Guard:**
   ```bash
   python gta_clipper.py cut --input "<SOURCE_MP4>" --output "clips/clip_01.mp4" --start 18 --end 46 --layout blur_pillarbox --hook-text "WAIT FOR THIS DETAIL" --strip-audio --register --title "Leonida Stunt"
   ```
4. **Update cross-platform views & surface Repost Winners:**
   ```bash
   python master_sheet.py update-metrics --clip-id GTA6-001 --platform tiktok --status "Viral Winner" --views 250000 --url "https://tiktok.com/..."
   python master_sheet.py reposts
   ```

## Guardrails
- Always check `copyright_safety`: flag GTA radio tracks as `raw_risk` until `--strip-audio` or replacement SFX is applied (`radio_stripped` / `voice_plus_sfx`).
- Never suppress timestamp collision warnings unless intentionally cutting an alternate hook variant (`--allow-overlap`).
