#!/usr/bin/env python3
"""磁盘恢复：DB 行丢失时从 project.json/script.txt/产物重建项目；孤儿任务清理；DB 备份。"""

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from server import store, workspace

CANONICAL = ["opening", "tts", "scenes", "timeline", "render", "mux", "qc", "publish_pack"]


class DiskRestoreTests(unittest.TestCase):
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

    def _make_project_dir(self, pid: str, done: set[str]) -> Path:
        path = workspace.PROJECTS_DIR / pid
        path.mkdir(parents=True, exist_ok=True)
        (path / "project.json").write_text(
            '{"id": "%s", "name": "磁盘项目", "template_id": "sleep-story", "template_name": "睡前故事"}' % pid,
            encoding="utf-8",
        )
        (path / "script.txt").write_text("第一段正文。第二段正文。", encoding="utf-8")
        for step, marker in {
            "opening": "opening/opening_tracks.json",
            "tts": "audio/manifest.json",
            "timeline": "timeline.json",
            "render": "render/rough.mp4",
            "mux": "output/final.mp4",
            "qc": "qc/report.json",
            "publish_pack": "publish/publish_pack.zip",
        }.items():
            if step in done:
                file = path / marker
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"x")
        if "scenes" in done:
            (path / "scenes").mkdir(exist_ok=True)
            (path / "scenes" / "s01.png").write_bytes(b"png")
        return path

    def test_restores_missing_project_row_from_disk(self):
        self._make_project_dir("recon1", {"opening", "tts", "scenes", "timeline", "render", "mux"})
        restored = workspace.restore_projects_from_disk()
        self.assertEqual(restored, ["recon1"])
        project = store.get_project("recon1")
        self.assertEqual(project["name"], "磁盘项目")
        self.assertEqual(project["template_id"], "sleep-story")
        self.assertIn("第一段正文", project["script"])
        steps = {job["step"]: job["state"] for job in store.list_jobs("recon1")}
        self.assertEqual(len(steps), 8)
        for step in ("opening", "tts", "scenes", "timeline", "render", "mux"):
            self.assertEqual(steps[step], "succeeded", step)
        self.assertEqual(steps["qc"], "pending")
        self.assertEqual(steps["publish_pack"], "pending")

    def test_skips_projects_already_in_db(self):
        self._make_project_dir("recon2", set())
        store.create_project("recon2", "已有项目", "sleep-story", "睡前故事", CANONICAL)
        self.assertEqual(workspace.restore_projects_from_disk(), [])
        self.assertEqual(store.get_project("recon2")["name"], "已有项目")

    def test_script_falls_back_to_segments_json(self):
        path = self._make_project_dir("recon3", set())
        (path / "script.txt").unlink()
        (path / "segments.json").write_text(
            '[{"id": "s01", "text": "分段一"}, {"id": "s02", "text": "分段二"}]',
            encoding="utf-8",
        )
        workspace.restore_projects_from_disk()
        self.assertIn("分段一", store.get_project("recon3")["script"])


class OrphanJobTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()

    def test_purges_jobs_without_project_row(self):
        store.create_project("real", "真实项目", "sleep-story", "睡前故事", CANONICAL)
        store.create_jobs("real", ["tts"])
        store.create_jobs("ghost", ["tts", "scenes"])
        removed = store.purge_orphan_jobs()
        self.assertEqual(removed, 1)
        self.assertEqual(len(store.list_jobs("real")), 1)
        self.assertEqual(store.list_jobs("ghost"), [])

    def test_purge_keeps_valid_projects(self):
        store.create_project("alive", "活着", "sleep-story", "睡前故事", CANONICAL)
        store.create_jobs("alive", ["tts"])
        self.assertEqual(store.purge_orphan_jobs(), 0)
        self.assertEqual(len(store.list_jobs("alive")), 1)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()

    def test_backup_creates_and_prunes(self):
        first = store.backup_db(keep=2)
        self.assertIsNotNone(first)
        store.backup_db(keep=2)
        third = store.backup_db(keep=2)
        backups = sorted((store.DATA_DIR / "backups").glob("studio-*.db"), key=lambda p: p.stat().st_mtime)
        self.assertEqual(len(backups), 2, "只保留最近 keep 份")
        self.assertIn(third, backups)
        self.assertNotIn(first, backups)


if __name__ == "__main__":
    unittest.main()


class AutoChainTests(unittest.TestCase):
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
        from server import pipeline
        self.pipeline = pipeline

    def _project(self, settings: dict):
        from server import workspace as ws
        store.create_project("chain1", "连跑项目", "sleep-story", "睡前故事", CANONICAL)
        store.create_jobs("chain1", CANONICAL)
        ws.save_project_settings("chain1", settings)
        return store.get_project("chain1")

    def test_auto_chain_starts_next_pending_job(self):
        pipeline = self.pipeline
        self._project({"auto_chain": True})
        jobs = {job["step"]: job for job in store.list_jobs("chain1")}
        for job in jobs.values():
            store.update_job(job["id"], state="succeeded")
        store.update_job(jobs["publish_pack"]["id"], state="pending")
        store.update_job(jobs["mux"]["id"], state="pending")
        started = []
        with patch.object(pipeline, "get_project", return_value=store.get_project("chain1")), \
             patch.object(pipeline, "start_job", side_effect=lambda job_id: started.append(job_id) or True):
            result = pipeline._auto_chain("chain1", "qc")
        self.assertEqual(result, "publish_pack")
        self.assertEqual(started, [jobs["publish_pack"]["id"]])

    def test_auto_chain_disabled_returns_none(self):
        pipeline = self.pipeline
        self._project({"auto_chain": False})
        with patch.object(pipeline, "get_project", return_value=store.get_project("chain1")), \
             patch.object(pipeline, "start_job", side_effect=lambda *_: True):
            self.assertIsNone(pipeline._auto_chain("chain1", "tts"))

    def test_auto_chain_stops_at_publish_pack(self):
        pipeline = self.pipeline
        self._project({"auto_chain": True})
        with patch.object(pipeline, "get_project", return_value=store.get_project("chain1")):
            self.assertIsNone(pipeline._auto_chain("chain1", "publish_pack"))

    def test_auto_chain_skips_running_target(self):
        pipeline = self.pipeline
        self._project({"auto_chain": True})
        jobs = {job["step"]: job for job in store.list_jobs("chain1")}
        for job in jobs.values():
            store.update_job(job["id"], state="succeeded")
        store.update_job(jobs["publish_pack"]["id"], state="running")
        with patch.object(pipeline, "get_project", return_value=store.get_project("chain1")), \
             patch.object(pipeline, "start_job", side_effect=lambda *_: True):
            self.assertIsNone(pipeline._auto_chain("chain1", "qc"))

    def test_settings_normalize_auto_chain_default_false(self):
        from server import workspace as ws
        self.assertFalse(ws.normalize_project_settings({})["auto_chain"])
        self.assertTrue(ws.normalize_project_settings({"auto_chain": 1})["auto_chain"])


class DailyBackupTests(unittest.TestCase):
    def test_backup_runs_immediately_and_repeats(self):
        from server import main

        calls = []
        stop = threading.Event()

        def fake_backup():
            calls.append(1)
            if len(calls) >= 2:
                stop.set()
            return Path("studio.db")

        with patch.object(main, "backup_db", side_effect=fake_backup):
            thread = main.start_daily_backup(interval=0.01, stop=stop)
            thread.join(timeout=2)
        self.assertGreaterEqual(len(calls), 2)
        self.assertFalse(thread.is_alive())

    def test_backup_failure_does_not_stop_loop(self):
        from server import main

        calls = []
        stop = threading.Event()

        def fake_backup():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("disk busy")
            stop.set()
            return None

        with patch.object(main, "backup_db", side_effect=fake_backup):
            thread = main.start_daily_backup(interval=0.01, stop=stop)
            thread.join(timeout=2)
        self.assertEqual(len(calls), 2)
        self.assertFalse(thread.is_alive())

    def test_create_server_is_shared_with_desktop_entry(self):
        from server import main

        with patch.object(main, "bootstrap") as boot, \
             patch.object(main, "ThreadingHTTPServer") as server_cls:
            result = main.create_server(port=0)
        boot.assert_called_once_with()
        server_cls.assert_called_once()
        self.assertEqual(server_cls.call_args.args[0], ("127.0.0.1", 0))
        self.assertIs(result, server_cls.return_value)
