#!/usr/bin/env python3
"""B8 可选 ASR 文字级 QC：默认关、开启后能转写比对、缺依赖不静默。

测的是行为契约：不开 asr_qc 主流程零感知；开了但没装 faster-whisper
要给出明确报错提示；转写与文稿的比对走同一套拼音相似度阈值。
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import asr_qc, store, workspace


class AsrQcCase(unittest.TestCase):
    project_id = "asr01"
    name = "睡前历史人物志·测试项目"

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", root / "projects"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        store.create_project(self.project_id, self.name, "sleep-story", "测试栏目", [])
        self.project = store.get_project(self.project_id)
        self.root = workspace.project_dir(self.project_id)

    def _write_segments(self, texts: list[str]) -> list[dict]:
        segments = [{"id": f"seg{i}", "text": text} for i, text in enumerate(texts)]
        (self.root / "segments.json").parent.mkdir(parents=True, exist_ok=True)
        (self.root / "segments.json").write_text(
            json.dumps(segments, ensure_ascii=False), encoding="utf-8")
        return segments

    def test_disabled_by_default_returns_none(self):
        self._write_segments(["第一段旁白"])
        self.assertIsNone(asr_qc.check_project(self.project))

    def test_settings_roundtrip_keeps_asr_qc(self):
        workspace.save_project_settings(self.project_id, {"asr_qc": True})
        self.assertTrue(workspace.get_project_settings(self.project_id).get("asr_qc"))
        # 关掉再存，默认值归位
        workspace.save_project_settings(self.project_id, {"asr_qc": False})
        self.assertFalse(workspace.get_project_settings(self.project_id).get("asr_qc"))

    def test_enabled_without_whisper_fails_loudly(self):
        self._write_segments(["第一段旁白"])
        workspace.save_project_settings(self.project_id, {"asr_qc": True})
        with patch.object(asr_qc, "available", return_value=False):
            check = asr_qc.check_project(self.project)
        self.assertIsNotNone(check)
        self.assertEqual(check["id"], "asr_transcript")
        self.assertFalse(check["ok"])
        self.assertIn("faster-whisper", check["detail"])

    def test_transcription_pass_writes_report(self):
        segments = self._write_segments(["东北王张作霖"])
        workspace.save_project_settings(self.project_id, {"asr_qc": True})
        audio_dir = self.root / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        (audio_dir / "seg0.wav").write_bytes(b"RIFF-fake")
        manifest = {"provider": "local_cosyvoice3",
                    "segments": [{"id": "seg0", "path": str(audio_dir / "seg0.wav")}]}
        (audio_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with patch.object(asr_qc, "available", return_value=True), \
             patch.object(asr_qc, "transcribe", return_value="东北王张作霖"):
            check = asr_qc.check_project(self.project, segments)
        self.assertTrue(check["ok"])
        report = json.loads((self.root / "qc" / "asr_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["passed"], 1)

    def test_transcription_mismatch_fails(self):
        segments = self._write_segments(["东北王张作霖"])
        workspace.save_project_settings(self.project_id, {"asr_qc": True})
        audio_dir = self.root / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        (audio_dir / "seg0.wav").write_bytes(b"RIFF-fake")
        manifest = {"provider": "local_cosyvoice3",
                    "segments": [{"id": "seg0", "path": str(audio_dir / "seg0.wav")}]}
        (audio_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        with patch.object(asr_qc, "available", return_value=True), \
             patch.object(asr_qc, "transcribe", return_value=" completely unrelated text "):
            check = asr_qc.check_project(self.project, segments)
        self.assertFalse(check["ok"])
        report = json.loads((self.root / "qc" / "asr_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "fail")

    def test_missing_audio_reported_not_crash(self):
        segments = self._write_segments(["东北王张作霖"])
        workspace.save_project_settings(self.project_id, {"asr_qc": True})
        with patch.object(asr_qc, "available", return_value=True):
            check = asr_qc.check_project(self.project, segments)
        self.assertFalse(check["ok"])
        report = json.loads((self.root / "qc" / "asr_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["segments"][0]["detail"], "缺少音频")


if __name__ == "__main__":
    unittest.main()
