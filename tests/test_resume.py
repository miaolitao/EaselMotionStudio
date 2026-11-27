#!/usr/bin/env python3
"""断点续跑与中断恢复：分段复用判定、服务重启后的 running 任务恢复。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import audio, store


class SegmentReuseTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.audio_dir = Path(self.tempdir.name)
        self.fingerprint = {"kind": "comfyui", "voice": "温情读书", "speed": 0.92, "model_version": ""}
        (self.audio_dir / "s01.wav").write_bytes(b"wav-bytes")
        (self.audio_dir / "s01.txt").write_text("夜色沉下来", encoding="utf-8")
        audio._record_segment_meta = audio._record_segment_meta  # noqa: PLW0127 - readability
        audio.write_json(self.audio_dir / ".engine.json", self.fingerprint)

    def test_matching_fingerprint_text_and_wav_is_reusable(self):
        self.assertTrue(audio._reusable_segment(self.audio_dir, "s01", "夜色沉下来", self.fingerprint))

    def test_engine_change_blocks_reuse(self):
        changed = {**self.fingerprint, "voice": "另一个音色"}
        self.assertFalse(audio._reusable_segment(self.audio_dir, "s01", "夜色沉下来", changed))

    def test_text_change_blocks_reuse(self):
        self.assertFalse(audio._reusable_segment(self.audio_dir, "s01", "改过的文案", self.fingerprint))

    def test_missing_wav_blocks_reuse(self):
        self.assertFalse(audio._reusable_segment(self.audio_dir, "s02", "夜色沉下来", self.fingerprint))

    def test_record_then_reuse_roundtrip(self):
        (self.audio_dir / "s03.wav").write_bytes(b"fresh")
        audio._record_segment_meta(self.audio_dir, "s03", "月光落下", self.fingerprint)
        self.assertTrue(audio._reusable_segment(self.audio_dir, "s03", "月光落下", self.fingerprint))

    def test_fingerprint_covers_voice_and_speed(self):
        base = audio._tts_engine_fingerprint({"voice": "a", "speed": 1.0})
        other_voice = audio._tts_engine_fingerprint({"voice": "b", "speed": 1.0})
        other_speed = audio._tts_engine_fingerprint({"voice": "a", "speed": 1.2})
        self.assertNotEqual(base, other_voice)
        self.assertNotEqual(base, other_speed)


class InterruptedJobRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        self.addCleanup(self.tempdir.cleanup)

    def test_running_jobs_are_marked_failed_on_recovery(self):
        from server.main import recover_interrupted_jobs

        store.create_project("rec-1", "恢复项目", "sleep-story", "助眠故事", ["opening", "tts"])
        store.create_jobs("rec-1", ["opening", "tts"])
        jobs = store.list_jobs("rec-1")
        store.update_job(jobs[0]["id"], state="succeeded")
        store.update_job(jobs[1]["id"], state="running", progress=70, message="CosyVoice3 36/42 完成")

        recovered = recover_interrupted_jobs()

        self.assertEqual(recovered, 1)
        tts = next(job for job in store.list_jobs("rec-1") if job["step"] == "tts")
        self.assertEqual(tts["state"], "failed")
        self.assertEqual(tts["progress"], 70)
        self.assertIn("重试", tts["message"])

    def test_recovery_skips_non_running_jobs(self):
        from server.main import recover_interrupted_jobs

        store.create_project("rec-2", "干净项目", "sleep-story", "助眠故事", ["tts"])
        store.create_jobs("rec-2", ["tts"])
        self.assertEqual(recover_interrupted_jobs(), 0)


if __name__ == "__main__":
    unittest.main()
