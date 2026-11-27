#!/usr/bin/env python3
"""旁白分段试听与单段改词重录：entries 数据、单段重录、改词写回文稿。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import audio, store, workspace


class NarrationEntriesTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", root / "data" / "projects"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        store.create_project("narr-1", "试听项目", "sleep-story", "助眠故事", ["tts"])
        self.project = store.get_project("narr-1")
        self.segments = [
            {"id": "s01", "index": 1, "text": "夜色沉下来", "character_count": 6, "warning": None},
            {"id": "s02", "index": 2, "text": "月光落在窗台", "character_count": 6, "warning": None},
        ]
        self.root = workspace.ensure_project(self.project, self.segments)
        audio_dir = self.root / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        # s01 有音频且有侧账（与文稿一致）；s02 只有侧账且已过时
        (audio_dir / "s01.wav").write_bytes(b"fake-wav")
        (audio_dir / "s01.txt").write_text("夜色沉下来\n", encoding="utf-8")
        (audio_dir / "s02.txt").write_text("旧版文案", encoding="utf-8")

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_entries_mark_stale_and_audio_url(self):
        entries = audio.narration_entries(self.project, self.segments)
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["id"], "s01")
        self.assertTrue(first["audio_url"] and "/media/" in first["audio_url"])
        self.assertFalse(first["stale"], "侧账与文稿一致不应标 stale")
        self.assertIsNotNone(first["duration"], "fake-wav 探不出时长也应返回字段")
        second = entries[1]
        self.assertIsNone(second["audio_url"], "没有 wav 不该给播放地址")
        self.assertTrue(second["stale"], "侧账与文稿不一致必须标 stale")

    def test_entries_without_sidecar_not_stale(self):
        (self.root / "audio" / "s02.txt").unlink()
        entries = audio.narration_entries(self.project, self.segments)
        self.assertFalse(entries[1]["stale"], "没有侧账无从比较，不应误标 stale")


class ResynthesizeSegmentTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", root / "data" / "projects"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        store.create_project("narr-2", "重录项目", "sleep-story", "助眠故事", ["tts"])
        self.project = store.get_project("narr-2")
        self.segments = [
            {"id": "s01", "index": 1, "text": "夜色沉下来", "character_count": 6, "warning": None},
            {"id": "s02", "index": 2, "text": "月光落在窗台", "character_count": 6, "warning": None},
        ]
        self.root = workspace.ensure_project(self.project, self.segments)
        self.audio_dir = self.root / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        (self.audio_dir / "s01.wav").write_bytes(b"old-wav")
        (self.audio_dir / "s01.txt").write_text("夜色沉下来\n", encoding="utf-8")
        # cosyvoice 引擎 + 项目音色
        self.config = {"providers": {"tts": {"active": "local_cosyvoice3", "local_cosyvoice3": {"type": "comfyui", "voice": "VoiceStudio_温情读书"}}}}
        self.logs = []
        self.log = lambda msg, *args: self.logs.append(str(msg))

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_resynthesize_overwrites_segment_and_sidecar(self):
        def fake_comfyui(project, segs, provider_config, work, log, gap, seed_salt=""):
            seg = segs[0]
            (work / f"{seg['id']}.wav").write_bytes(b"new-wav")
            self.assertEqual(seg["text"], "夜色沉下来")
            self.assertEqual(provider_config.get("voice"), "VoiceStudio_温情读书", "必须带上项目音色")

        with patch.object(audio, "_comfyui_tts", side_effect=fake_comfyui), \
             patch.object(audio, "_probe_duration", return_value=2.5):
            result = audio.resynthesize_segment(self.project, self.segments, "s01", self.config, self.log)
        self.assertEqual(result["id"], "s01")
        self.assertEqual(result["duration"], 2.5)
        self.assertEqual((self.audio_dir / "s01.wav").read_bytes(), b"new-wav")
        self.assertEqual((self.audio_dir / "s01.txt").read_text(encoding="utf-8").strip(), "夜色沉下来")
        self.assertTrue(any("重录" in msg for msg in self.logs))

    def test_resynthesize_clears_sidecar_on_failure(self):
        with patch.object(audio, "_comfyui_tts", side_effect=audio.AudioError("引擎挂了")):
            with self.assertRaises(audio.AudioError):
                audio.resynthesize_segment(self.project, self.segments, "s01", self.config, self.log)
        self.assertFalse((self.audio_dir / "s01.wav").exists(), "重录失败旧音频应已清掉")
        self.assertFalse((self.audio_dir / "s01.txt").exists(), "重录失败旧侧账应已清掉")

    def test_resynthesize_rejects_unknown_segment_and_engine(self):
        with self.assertRaises(audio.AudioError):
            audio.resynthesize_segment(self.project, self.segments, "s99", self.config, self.log)
        bad_config = {"providers": {"tts": {"active": "silence", "silence": {"type": "silence"}}}}
        with self.assertRaises(audio.AudioError):
            audio.resynthesize_segment(self.project, self.segments, "s01", bad_config, self.log)


if __name__ == "__main__":
    unittest.main()
