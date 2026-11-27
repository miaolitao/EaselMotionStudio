#!/usr/bin/env python3
"""并发/数据安全回归：项目变更锁、原子 JSON、TTS 报告不再自证。"""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from server import pipeline, sleep_story, workspace


class MutationLockTests(unittest.TestCase):
    def setUp(self):
        with pipeline._lock:
            pipeline._running.clear()
            pipeline._mutating.clear()

    def tearDown(self):
        with pipeline._lock:
            pipeline._running.clear()
            pipeline._mutating.clear()

    def test_mutation_blocks_new_lanes(self):
        with pipeline.project_mutation("p1"):
            self.assertFalse(pipeline._begin("p1", "exclusive"))
            self.assertFalse(pipeline._begin("p1", "audio"))
        self.assertTrue(pipeline._begin("p1", "exclusive"))
        pipeline._end("p1", "exclusive")

    def test_mutation_refuses_running_project(self):
        self.assertTrue(pipeline._begin("p1", "audio"))
        with self.assertRaises(pipeline.ProjectBusy):
            with pipeline.project_mutation("p1"):
                pass
        pipeline._end("p1", "audio")
        with pipeline.project_mutation("p1"):
            self.assertIn("p1", pipeline._mutating)


class AtomicJsonTests(unittest.TestCase):
    def test_concurrent_writers_never_expose_partial_json(self):
        with tempfile.TemporaryDirectory() as tempdir:
            target = Path(tempdir) / "settings.json"

            def writer(index):
                for _ in range(30):
                    workspace.write_json(target, {"writer": index, "items": list(range(50))})

            threads = [threading.Thread(target=writer, args=(index,)) for index in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertIn("writer", data)
            self.assertEqual(len(data["items"]), 50)


class TtsReportHonestyTests(unittest.TestCase):
    def test_report_does_not_fake_text_score(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            project_dir = root / "p1"
            (project_dir / "audio").mkdir(parents=True)
            (project_dir / "audio" / "manifest.json").write_text(
                json.dumps({"provider": "system_tts", "segments": [{"id": "s01", "duration": 2.0, "path": "audio/s01.wav"}]}),
                encoding="utf-8",
            )
            with patch.object(workspace, "PROJECTS_DIR", root):
                report = sleep_story.build_tts_report({"id": "p1"}, [{"id": "s01", "text": "夜色沉下来"}])
            self.assertEqual(report[0]["method"], "duration_only")
            self.assertIsNone(report[0]["score"])
            self.assertTrue(report[0]["ok"])


class LightSummaryTests(unittest.TestCase):
    def test_light_summary_skips_heavy_fields(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / "p1" / "output").mkdir(parents=True)
            (root / "p1" / "timeline.json").write_text(json.dumps({"duration": 6.0}), encoding="utf-8")
            (root / "p1" / "qc").mkdir()
            (root / "p1" / "qc" / "report.json").write_text(json.dumps({"status": "pass"}), encoding="utf-8")
            (root / "p1" / "output" / "final.mp4").write_bytes(b"v")
            (root / "p1" / "scenes").mkdir()
            (root / "p1" / "scenes" / "s01.png").write_bytes(b"i")
            with patch.object(workspace, "PROJECTS_DIR", root):
                light = workspace.summary("p1", light=True)
                full = workspace.summary("p1")
            self.assertIsNone(light["timeline"])
            self.assertIsNone(light["qc"])
            self.assertEqual(light["artifacts"], [])
            self.assertTrue(light["video_url"])
            self.assertEqual(full["timeline"]["duration"], 6.0)
            self.assertEqual(full["qc"]["status"], "pass")
            self.assertTrue(full["artifacts"])