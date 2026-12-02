# GTA 6 Clip Factory & Cross-Platform Master Sheet

![GTA 6 Clip Factory Gaming Layouts & Safe-Zone Blueprint](assets/layouts_comparison.svg)

An open-source **batch FFmpeg 9:16 gaming clipper + Cross-Platform Master Sheet & Agency Ledger** built specifically for **GTA 6**, FiveM/RP highlights, and streamer reaction VODs—solving the 6 major workflow gaps where podcast-first AI tools (OpusClip, Klap, CapCut) fall short.

---

## Live Master Sheet Snapshot

<!-- MASTER_SHEET:START -->
_Last synced: `2026-12-02T09:51:52Z` — **2 clips** | **180,000 total views** | **0 breakout alerts** | **$360.00 est. payout** | **1 repost alerts**_

| Clip ID | Title | Layout | Safety | YT Shorts | TikTok | IG Reels | X | Total Views | 24h Velocity |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `GTA6-101` | Vice City Stunt | `split_cam` | `game_sfx_only` | 0 | 180,000 | 0 | 0 | **180,000** | +0 |
| `GTA6-102` | Different VOD Cut | `split_cam` | `raw_risk` | 0 | 0 | 0 | 0 | **0** | +0 |
<!-- MASTER_SHEET:END -->

---

## Complete Feature Suite (Core = Zero Pip Dependencies)

### 1. Clip Cutting & Viral Formatting (`gta_clipper.py`)
- **`batch` Factory Mode:** Auto-scans VODs for non-verbal audio spikes + visual scene cuts, skips already-clipped timestamps in `data/master_clips.csv`, exports 1080x1920 clips + JPG thumbnails, and auto-registers every clip.
- **`ingest` Slice Downloader:** Uses optional `yt-dlp --download-sections` so you only download the exact `[start, end]` timestamps instead of 25 GB 4-hour VODs.
- **Gaming-Native 9:16 Presets:** `split_cam` (35% facecam corner + 65% clean game), `blur_pillarbox` (preserves 100% of minimap/HUD/subtitles), `action_focus`, and `cinematic_zoom`.
- **Cold-Open `--climax-first` & `--ab-hooks`:** Generates both Hook A (standard) and Hook B (1.8s climax teaser prepended at `00:00`) for split-testing.
- **Copyright Audio Safety & Originality Layer:** `--strip-audio` (eliminates GTA radio Content-ID risk), `--bgm` mixing + `loudnorm`, `--logo` watermark overlay, and `--srt` pop-caption burn-in (`transcribe` helper via optional `faster-whisper`).

### 2. Cross-Platform Master Sheet, Multi-Account Ledger & Bounties (`master_sheet.py`, `metrics_sync.py`)
- **Timestamp Overlap + Per-Account Duplicate Guard:** Blocks overlapping cuts on the same VOD in `data/master_clips.csv` and blocks double-posting the same clip to the same account in `data/posting_log.csv`.
- **Live Metrics Sync + 24h Breakout Velocity Radar:** Refresh live stats via `metrics_sync.py` (uses optional `yt-dlp`) and record daily snapshots in `data/history.csv` to spot breakout velocity spikes early.
- **Repost Opportunity Queue:** Surfaces viral hits on TikTok/Shorts that are still `Not Posted` on Reels/X/Kick.
- **Bounty Campaign Proof Exporter:** Validates qualifying clips (duration >= 15s, views threshold, excludes `raw_risk`) and exports Markdown/CSV payout invoices (`bounty-report`).

### 3. Community Timestamp Bank & GitHub Issue-Ops (`data/timestamps_bank.json`)
- Browse verified GTA 6 timestamps inside the Command Center (**GTA 6 Timestamp Bank** tab) and load them into the FFmpeg Studio in 1 click.
- Contributors can submit new golden moments via [GitHub Issues](../../issues/new?template=submit_timestamp.yml), which auto-commits to `data/timestamps_bank.json` via GitHub Actions.

---

## Quick Start

### Zero-Code Local Studio (Windows)
Double-click `start_studio.bat` (or run `python -m http.server 8000` and open `http://127.0.0.1:8000`).

### CLI Workflow
```bash
# 1. Download ONLY seconds 840..880 from a VOD (requires optional yt-dlp)
python gta_clipper.py ingest --url "https://youtube.com/watch?v=..." --start 840 --end 880 --output raw_vods/slice.mp4

# 2. Batch-cut top 8 non-verbal highlights + thumbnails + A/B climax hooks + register
python gta_clipper.py batch --input raw_vods/slice.mp4 --output-dir clips --top-n 8 --layout split_cam --strip-audio --ab-hooks --auto-register

# 3. Log a multi-account post & export a verified bounty payout report
python master_sheet.py log-post --clip-id GTA6-002 --platform tiktok --account "@VicePhysicsES" --language ES --views 145000 --url "https://tiktok.com/..."
python master_sheet.py bounty-report --min-views 5000
```

Read the full market gap analysis in [deep_analysis.md](deep_analysis.md). See [requirements-optional.txt](requirements-optional.txt) for optional `yt-dlp` / `faster-whisper` add-ons. MIT Licensed ([LICENSE](LICENSE)).
---

## Mandatory Disclaimers & Open-Source Limitations

- **Automated Workflow & Public Signal Estimates:** Templates, analytics trackers, and scheduling workflows in this repository process public inputs or sample data and are provided **"as-is"** without guarantees of platform reach, revenue, or growth outcomes.
- **Platform Rules & Intellectual Property:** Users are solely responsible for complying with third-party platform Terms of Service, copyright/fair-use rules, API quotas, and content disclosure requirements.
- **No Endorsement:** All third-party brand names, software, platform UIs, and media trademarks belong to their respective owners; verify facts and permissions independently before publishing.
