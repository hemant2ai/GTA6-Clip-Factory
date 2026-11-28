import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import gta_clipper
import issue_timestamp_ingest
import master_sheet
import metrics_sync


class TestGTA6ClipFactory(unittest.TestCase):
    def test_timestamp_collision_detection_and_repost_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "master_clips.csv"
            json_path = Path(tmp) / "master_tracker.json"
            hist_path = Path(tmp) / "history.csv"
            log_path = Path(tmp) / "posting_log.csv"

            row1, overlaps = master_sheet.upsert_clip(
                {
                    "clip_id": "GTA6-101",
                    "title": "Vice City Stunt",
                    "source_vod": "vod_alpha.mp4",
                    "start_sec": 10,
                    "end_sec": 40,
                    "layout_preset": "split_cam",
                    "tiktok_status": "Viral Winner",
                    "tiktok_views": 180000,
                    "campaign_cpm_usd": 2.0,
                },
                csv_path=csv_path,
            )
            self.assertEqual(row1["clip_id"], "GTA6-101")
            self.assertEqual(overlaps, [])

            with self.assertRaises(ValueError):
                master_sheet.upsert_clip(
                    {"title": "Duplicate Cut", "source_vod": "vod_alpha.mp4", "start_sec": 25, "end_sec": 55},
                    csv_path=csv_path,
                )

            row2, _ = master_sheet.upsert_clip(
                {
                    "title": "Different VOD Cut",
                    "source_vod": "vod_beta.mp4",
                    "start_sec": 25,
                    "end_sec": 55,
                    "copyright_safety": "raw_risk",
                },
                csv_path=csv_path,
            )
            self.assertEqual(row2["clip_id"], "GTA6-102")

            analytics = master_sheet.sync_outputs(
                csv_path=csv_path, json_path=json_path, history_path=hist_path, posting_log_path=log_path
            )
            self.assertEqual(analytics["total_clips"], 2)
            self.assertEqual(analytics["total_views"], 180000)
            self.assertEqual(analytics["total_est_payout_usd"], 360.0)
            self.assertEqual(analytics["repost_opportunities_count"], 1)
            self.assertEqual(analytics["raw_risk_clips"], 1)

    def test_multi_account_ledger_live_sync_velocity_and_bounty_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            csv_path = tmp_dir / "master_clips.csv"
            log_path = tmp_dir / "posting_log.csv"
            hist_path = tmp_dir / "history.csv"
            json_path = tmp_dir / "master_tracker.json"

            master_sheet.upsert_clip(
                {
                    "clip_id": "GTA6-201",
                    "title": "Leonida Highway Chase",
                    "source_vod": "vod_x.mp4",
                    "start_sec": 5,
                    "end_sec": 30,
                    "copyright_safety": "radio_stripped",
                    "campaign_cpm_usd": 1.5,
                },
                csv_path=csv_path,
            )

            # Log baseline snapshot at 10,000 views
            master_sheet.log_account_post(
                clip_id="GTA6-201",
                platform="tiktok",
                account_handle="@ViceEN",
                language="EN",
                views=10000,
                url="https://tiktok.com/@viceen/video/12345",
                log_path=log_path,
                csv_path=csv_path,
            )
            master_sheet.record_history_snapshot(
                master_sheet.load_clips(csv_path), history_path=hist_path, snapshot_date="2026-11-27"
            )

            # Adding same clip to same account again without URL raises duplicate error
            with self.assertRaises(ValueError):
                master_sheet.log_account_post(
                    clip_id="GTA6-201",
                    platform="tiktok",
                    account_handle="@ViceEN",
                    views=11000,
                    log_path=log_path,
                    csv_path=csv_path,
                )

            # Simulate live metrics sync jumping views from 10,000 -> 45,000 (+35,000 breakout!)
            res = metrics_sync.sync_live_metrics(
                fetcher=lambda url: {"views": 45000, "likes": 3200, "comments": 95},
                csv_path=csv_path,
                log_path=log_path,
                history_path=hist_path,
            )
            self.assertEqual(res["updated_urls"], 1)
            self.assertEqual(res["total_views"], 45000)
            self.assertEqual(res["breakout_clips_count"], 1)

            analytics = master_sheet.sync_outputs(
                csv_path=csv_path, json_path=json_path, posting_log_path=log_path, history_path=hist_path
            )
            bounty = master_sheet.generate_bounty_report(analytics["clips"], min_views=5000)
            self.assertEqual(bounty["qualifying_count"], 1)
            self.assertEqual(bounty["total_bounty_usd"], 67.5)

    def test_ingest_dry_run_and_issue_timestamp_parser(self) -> None:
        cmd = gta_clipper.ingest_section(
            "https://youtube.com/watch?v=demo", Path("out.mp4"), start_sec=65, end_sec=95, dry_run=True
        )
        joined = " ".join(cmd)
        self.assertIn("--download-sections", joined)
        self.assertIn("*00:01:05-00:01:35", joined)

        with tempfile.TemporaryDirectory() as tmp:
            bank_path = Path(tmp) / "timestamps.json"
            issue_body = (
                "### Source Video Name\nGTA 6 Trailer 2\n\n"
                "### Moment Title\nVice Strip Sunset\n\n"
                "### Start Second (integer or decimal)\n14\n\n"
                "### End Second (integer or decimal)\n38\n\n"
                "### Recommended 9:16 Layout Preset\nblur_pillarbox\n\n"
                "### Suggested Viral Hook Text\nLook at the water refraction\n"
            )
            added = issue_timestamp_ingest.ingest_timestamp_from_issue(issue_body, bank_path=bank_path)
            self.assertEqual(added["id"], "TS-001")
            self.assertEqual(added["recommended_layout"], "blur_pillarbox")

    def test_ffmpeg_command_builder_presets_logo_bgm_srt_climax(self) -> None:
        for preset in gta_clipper.LAYOUT_PRESETS:
            cmd = gta_clipper.build_ffmpeg_command(
                Path("input.mp4"),
                Path("out.mp4"),
                start_sec=12.5,
                end_sec=40.5,
                layout=preset,
                facecam_corner="bottom_right",
                strip_audio=True,
                logo_path=Path("logo.png"),
                bgm_path=Path("bgm.mp3"),
                srt_path=Path("subs.srt"),
                climax_first=True,
            )
            joined = " ".join(cmd)
            self.assertIn("-ss 12.5", joined)
            self.assertIn("subtitles=", joined)
            self.assertIn("overlay=W-w-36:145", joined)
            self.assertIn("concat=n=2:v=1:a=0", joined)

    def test_real_ffmpeg_climax_first_and_batch_pipeline(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg/ffprobe not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_mp4 = tmp_dir / "synthetic_vod.mp4"
            out_b = tmp_dir / "clip_climax.mp4"
            batch_dir = tmp_dir / "batch_out"

            synth_cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=6:size=1280x720:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=6",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(src_mp4),
            ]
            subprocess.run(synth_cmd, capture_output=True, check=True)

            # Real climax-first vertical cut
            gta_clipper.cut_clip(
                src_mp4,
                out_b,
                start_sec=0.5,
                end_sec=5.0,
                layout="split_cam",
                strip_audio=True,
                climax_first=True,
            )
            info = gta_clipper.probe_video(out_b)
            self.assertEqual(info["width"], 1080)
            self.assertEqual(info["height"], 1920)
            self.assertGreaterEqual(info["duration"], 5.0)

            # Real batch run with thumbnail generation
            batch_created = gta_clipper.run_batch(
                src_mp4,
                batch_dir,
                top_n=1,
                clip_len=4.0,
                layout="blur_pillarbox",
                strip_audio=True,
                auto_register=False,
            )
            self.assertEqual(len(batch_created), 1)
            self.assertTrue(Path(batch_created[0]["file"]).exists())
            self.assertTrue(Path(batch_created[0]["thumb"]).exists())


if __name__ == "__main__":
    unittest.main()
