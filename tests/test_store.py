#!/usr/bin/env python3

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.patcher = patch.object(store, "DATA_DIR", Path(self.tempdir.name))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.db_patcher = patch.object(store, "DB_PATH", Path(self.tempdir.name) / "test.db")
        self.db_patcher.start()
        self.addCleanup(self.db_patcher.stop)
        store.init_db()

    def test_project_lifecycle(self):
        project = store.create_project("p1", "测试项目", "sleep-story", "睡前故事", ["opening", "tts"])
        self.assertEqual(project["name"], "测试项目")
        self.assertEqual(store.list_projects()[0]["id"], "p1")

        updated = store.update_project_script("p1", "第一段。")
        self.assertEqual(updated["script"], "第一段。")

        renamed = store.update_project_name("p1", "新名字")
        self.assertEqual(renamed["name"], "新名字")

        self.assertTrue(store.delete_project("p1"))
        self.assertIsNone(store.get_project("p1"))

    def test_job_lifecycle(self):
        store.create_project("p2", "任务项目", "sleep-story", "睡前故事", ["tts"])
        jobs = store.create_jobs("p2", ["tts"])
        self.assertEqual(len(jobs), 1)
        job_id = jobs[0]["id"]

        store.update_job(job_id, state="running", progress=50)
        job = store.get_job(job_id)
        self.assertEqual(job["state"], "running")
        self.assertEqual(job["progress"], 50)

        store.update_job(job_id, state="succeeded", progress=100)
        self.assertEqual(store.get_job(job_id)["state"], "succeeded")

    def test_settings_roundtrip(self):
        store.set_setting("provider_config", {"providers": {}})
        self.assertEqual(store.get_setting("provider_config"), {"providers": {}})
        self.assertEqual(store.get_setting("missing", {"fallback": True}), {"fallback": True})


if __name__ == "__main__":
    unittest.main()
