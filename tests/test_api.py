#!/usr/bin/env python3

import unittest
from unittest.mock import patch

from server.main import previous_job_blocker, public_project, segment_text


class SegmentTests(unittest.TestCase):
    def test_segments_are_limited_to_150_chars(self):
        text = "。".join(["这是一句测试文字" for _ in range(30)]) + "。"
        segments = segment_text(text)
        self.assertGreater(len(segments), 1)
        self.assertTrue(all(item["character_count"] <= 150 for item in segments))

    def test_empty_text_returns_no_segments(self):
        self.assertEqual(segment_text(""), [])


class ProjectTests(unittest.TestCase):
    def test_public_project_contains_segments_and_progress(self):
        project = {
            "id": "test",
            "name": "Test",
            "script": "第一句。第二句。",
            "workflow": ["opening", "tts"]
        }
        result = public_project(project)
        self.assertEqual(len(result["segments"]), 1)
        self.assertEqual(result["progress"], {"total": 2, "completed": 0})


class JobOrderTests(unittest.TestCase):
    def test_previous_job_blocker_returns_first_unfinished_step(self):
        jobs = [
            {"id": "j1", "project_id": "p1", "step": "opening", "state": "succeeded"},
            {"id": "j2", "project_id": "p1", "step": "tts", "state": "pending"},
            {"id": "j3", "project_id": "p1", "step": "scenes", "state": "pending"},
            {"id": "j4", "project_id": "p1", "step": "timeline", "state": "pending"},
            {"id": "j5", "project_id": "p1", "step": "render", "state": "pending"},
        ]
        with patch("server.main.list_jobs", return_value=jobs):
            # 分镜与旁白是平行道：pending 的旁白不阻塞分镜
            self.assertIsNone(previous_job_blocker("p1", jobs[2]))
            # 渲染走独占道：未完成的旁白阻塞它
            blocker = previous_job_blocker("p1", jobs[4])
        self.assertEqual(blocker["id"], "j2")

    def test_previous_job_blocker_allows_first_step(self):
        jobs = [{"id": "j1", "project_id": "p1", "step": "opening", "state": "pending"}]
        with patch("server.main.list_jobs", return_value=jobs):
            self.assertIsNone(previous_job_blocker("p1", jobs[0]))


if __name__ == "__main__":
    unittest.main()
