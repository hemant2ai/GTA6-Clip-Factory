import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import gta_clipper
import master_sheet


class TestGTA6ClipFactory(unittest.TestCase):
    def test_timestamp_collision_detection_and_repost_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "master_clips.csv"
            json_path = Path(tmp) / "master_tracker.json"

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

            # Overlapping timestamp on same source VOD must raise unless allow_overlap=True
            with self.assertRaises(ValueError):
                master_sheet.upsert_clip(
                    {
                        "title": "Duplicate Cut",
                        "source_vod": "vod_alpha.mp4",
                        "start_sec": 25,
                        "end_sec": 55,
                    },
                    csv_path=csv_path,
                )

            # Same timestamps on a different source VOD succeed cleanly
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

            analytics = master_sheet.sync_outputs(csv_path=csv_path, json_path=json_path)
            self.assertEqual(analytics["total_clips"], 2)
            self.assertEqual(analytics["total_views"], 180000)
            self.assertEqual(analytics["total_est_payout_usd"], 360.0)
            self.assertEqual(analytics["repost_opportunities_count"], 1)
            self.assertEqual(analytics["raw_risk_clips"], 1)
            self.assertEqual(analytics["repost_queue"][0]["clip_id"], "GTA6-101")
            self.assertTrue(json_path.exists())

    def test_ffmpeg_command_builder_and_presets(self) -> None:
        for preset in gta_clipper.LAYOUT_PRESETS:
            cmd = gta_clipper.build_ffmpeg_command(
                Path("input.mp4"),
                Path("out.mp4"),
                start_sec=12.5,
                end_sec=40.5,
                layout=preset,
                facecam_corner="bottom_right",
                strip_audio=True,
            )
            joined = " ".join(cmd)
            self.assertIn("-ss 12.5", joined)
            self.assertIn("-t 28.0", joined)
            self.assertIn("-an", joined)
            self.assertIn("1080", joined)

    def test_real_ffmpeg_peak_detection_and_split_cam_cut(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg/ffprobe not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_mp4 = tmp_dir / "synthetic_vod.mp4"
            out_mp4 = tmp_dir / "clip_split.mp4"

            # Synthesize a 4-second 1280x720 video with a loud beep + scene flash
            synth_cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=4:size=1280x720:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=4",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(src_mp4),
            ]
            subprocess.run(synth_cmd, capture_output=True, check=True)

            peaks = gta_clipper.detect_action_peaks(src_mp4, top_n=2, clip_len=2.0, min_gap_sec=1.0)
            self.assertGreaterEqual(len(peaks), 1)

            gta_clipper.cut_clip(
                src_mp4,
                out_mp4,
                start_sec=0.5,
                end_sec=2.5,
                layout="split_cam",
                facecam_corner="top_left",
                strip_audio=False,
                normalize_audio=True,
                dry_run=False,
            )
            self.assertTrue(out_mp4.exists())
            info = gta_clipper.probe_video(out_mp4)
            self.assertEqual(info["width"], 1080)
            self.assertEqual(info["height"], 1920)
            self.assertGreaterEqual(info["duration"], 1.8)


if __name__ == "__main__":
    unittest.main()
