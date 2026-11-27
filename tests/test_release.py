#!/usr/bin/env python3
"""发布闭环：生成完成 ≠ 已发布，只有人工「发布视频」才写发布记录。"""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from server import publish, workspace


class ReleaseFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._patch = patch.object(workspace, "PROJECTS_DIR", self.root)
        self._patch.start()
        self.project = {"id": "p1", "name": "测试项目", "template_name": "睡前故事"}
        base = self.root / "p1"
        (base / "output").mkdir(parents=True)
        (base / "publish").mkdir(parents=True)
        (base / "output" / "final.mp4").write_bytes(b"fake-video")
        with zipfile.ZipFile(base / "publish" / "publish_pack.zip", "w") as archive:
            archive.writestr("final.mp4", b"fake-video")
        workspace.write_json(base / "publish" / "metadata.json", {"title": "标题", "duration": 61.5})

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_release_writes_record(self):
        record = publish.release(self.project, channels=["抖音", "视频号"], note="晚八点档")
        self.assertEqual(record["channels"], ["抖音", "视频号"])
        self.assertEqual(record["note"], "晚八点档")
        self.assertEqual(record["title"], "标题")
        self.assertEqual(record["operator"], "manual")
        self.assertAlmostEqual(record["duration"], 61.5)
        stored = publish.read_release("p1")
        self.assertEqual(stored["released_at"], record["released_at"])
        self.assertIsNotNone(workspace.summary("p1")["release"])

    def test_release_requires_pack(self):
        (self.root / "p1" / "publish" / "publish_pack.zip").unlink()
        with self.assertRaises(FileNotFoundError):
            publish.release(self.project)
        self.assertIsNone(publish.read_release("p1"))

    def test_release_requires_video(self):
        (self.root / "p1" / "output" / "final.mp4").unlink()
        with self.assertRaises(FileNotFoundError):
            publish.release(self.project)

    def test_default_channel_when_empty(self):
        record = publish.release(self.project, channels=[])
        self.assertTrue(record["channels"])

    def test_revoke_removes_record(self):
        publish.release(self.project)
        self.assertTrue(publish.revoke("p1"))
        self.assertIsNone(publish.read_release("p1"))
        self.assertFalse(publish.revoke("p1"))

    def test_script_reset_drops_release(self):
        publish.release(self.project)
        workspace.reset_generated("p1")
        self.assertIsNone(publish.read_release("p1"))


class PipelineStatusTests(unittest.TestCase):
    def test_pipeline_never_marks_project_published(self):
        source = (Path(__file__).resolve().parents[1] / "server" / "pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn('"published"', source, "生成流程不能把项目标成已发布，发布必须由人工触发")

    def test_publish_pack_does_not_mark_published(self):
        source = (Path(__file__).resolve().parents[1] / "server" / "main.py").read_text(encoding="utf-8")
        post = source[source.index("def post_project_route"):]
        publish_block = post[post.index('if action == "publish":'): post.index('if action == "release":')]
        self.assertIn('"qc_ready"', publish_block)
        self.assertNotIn('"published"', publish_block)

class LegacyStatusTests(unittest.TestCase):
    """旧数据里「生成完成就 published」要按「待发布」呈现。"""

    def test_published_without_release_falls_back_to_qc_ready(self):
        from server import main as server_main
        project = {"id": "legacy", "name": "旧项目", "template_id": "sleep-story", "status": "published", "workflow": ["opening"]}
        with patch.object(server_main, "get_project", return_value=project), \
             patch.object(server_main, "ensure_workflow", return_value=[]), \
             patch.object(server_main, "list_jobs", return_value=[]), \
             patch.object(server_main.pipeline, "resolved_providers", return_value={}), \
             patch.object(server_main.pipeline, "is_running", return_value=False), \
             patch.object(server_main.workspace, "get_project_settings", return_value={}), \
             patch.object(server_main.workspace, "summary", return_value={"release": None}):
            result = server_main.public_project(dict(project))
        self.assertEqual(result["status"], "qc_ready")

    def test_published_with_release_stays_published(self):
        from server import main as server_main
        project = {"id": "legacy", "name": "旧项目", "template_id": "sleep-story", "status": "published", "workflow": ["opening"]}
        with patch.object(server_main, "get_project", return_value=project), \
             patch.object(server_main, "ensure_workflow", return_value=[]), \
             patch.object(server_main, "list_jobs", return_value=[]), \
             patch.object(server_main.pipeline, "resolved_providers", return_value={}), \
             patch.object(server_main.pipeline, "is_running", return_value=False), \
             patch.object(server_main.workspace, "get_project_settings", return_value={}), \
             patch.object(server_main.workspace, "summary", return_value={"release": {"released_at": "x"}}):
            result = server_main.public_project(dict(project))
        self.assertEqual(result["status"], "published")


if __name__ == "__main__":
    unittest.main()
