#!/usr/bin/env python3
"""Pipeline contract: one canonical 8-step flow for every template."""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import pipeline, providers, store, workspace

CANONICAL = ["opening", "tts", "scenes", "timeline", "render", "mux", "qc", "publish_pack"]


class PipelineContractTests(unittest.TestCase):
    def test_registry_declares_one_pipeline(self):
        self.assertEqual(pipeline.TEMPLATES["pipeline"], CANONICAL)

    def test_every_template_uses_the_sleep_story_pipeline(self):
        for template in pipeline.TEMPLATES["templates"]:
            with self.subTest(template=template["id"]):
                self.assertEqual(template["workflow"], CANONICAL)


class WorkflowMigrationTests(unittest.TestCase):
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

    def _project(self, project_id: str, workflow: list[str]) -> str:
        store.create_project(project_id, "测试项目", "short-drama", "短剧", workflow)
        store.create_jobs(project_id, workflow)
        return project_id

    def test_sync_workflow_keeps_finished_steps(self):
        legacy = ["story_bible", "opening", "tts"]
        project_id = self._project("wf-legacy", legacy)
        jobs = store.list_jobs(project_id)
        store.update_job(jobs[1]["id"], state="succeeded", progress=100, message="旧片头完成")

        migrated = store.sync_workflow(project_id, CANONICAL)

        self.assertEqual([job["step"] for job in migrated], CANONICAL)
        self.assertNotIn("story_bible", [job["step"] for job in migrated])
        opening = next(job for job in migrated if job["step"] == "opening")
        self.assertEqual(opening["state"], "succeeded", "已完成步骤的状态需要保留")
        self.assertEqual(opening["message"], "旧片头完成")
        for step in ("tts", "scenes", "qc", "publish_pack"):
            job = next(item for item in migrated if item["step"] == step)
            self.assertEqual(job["state"], "pending", f"{step} 需要重新排队")
        project = store.get_project(project_id)
        self.assertIn("publish_pack", project["workflow"])

    def test_invalidate_downstream_resets_later_steps(self):
        project_id = self._project("wf-invalidate", CANONICAL)
        jobs = store.list_jobs(project_id)
        for job in jobs[:3]:
            store.update_job(job["id"], state="succeeded", progress=100, message="done")

        pipeline._invalidate_downstream(project_id, "tts")

        states = {job["step"]: job["state"] for job in store.list_jobs(project_id)}
        self.assertEqual(states["opening"], "succeeded")
        self.assertEqual(states["tts"], "succeeded")
        self.assertEqual(
            states["scenes"], "succeeded",
            "分镜与旁白平行道互不依赖：旁白更新不应作废分镜产物",
        )
        for step in CANONICAL[3:]:
            self.assertEqual(states[step], "pending", f"{step} 应被上游更新失效")


class ParallelLaneTests(unittest.TestCase):
    """audio（旁白/片头）与 image（分镜）分道并行；独占步骤与一切互斥。"""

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
        self.project_id = "wf-parallel"
        store.create_project(self.project_id, "并行项目", "sleep-story", "睡前故事", CANONICAL)
        store.create_jobs(self.project_id, CANONICAL)

    def _begin(self, lane):
        return pipeline._begin(self.project_id, lane)

    def test_step_lane_mapping(self):
        self.assertEqual(pipeline.step_lane("tts"), "audio")
        self.assertEqual(pipeline.step_lane("opening"), "audio")
        self.assertEqual(pipeline.step_lane("scenes"), "image")
        for step in ("timeline", "render", "mux", "qc", "publish_pack"):
            self.assertEqual(pipeline.step_lane(step), "exclusive", step)

    def test_audio_and_image_lanes_run_in_parallel(self):
        self.assertTrue(self._begin("audio"))
        self.assertTrue(self._begin("image"), "旁白运行时分镜应该可以启动")
        self.assertTrue(pipeline.is_running(self.project_id))
        pipeline._end(self.project_id, "audio")
        pipeline._end(self.project_id, "image")
        self.assertFalse(pipeline.is_running(self.project_id))

    def test_same_lane_is_serial(self):
        self.assertTrue(self._begin("audio"))
        self.assertFalse(self._begin("audio"), "同道任务写同一批产物，必须串行")
        pipeline._end(self.project_id, "audio")

    def test_exclusive_step_conflicts_with_everything(self):
        self.assertTrue(self._begin("audio"))
        self.assertFalse(self._begin("exclusive"))
        pipeline._end(self.project_id, "audio")
        self.assertTrue(self._begin("exclusive"))
        self.assertFalse(self._begin("image"), "独占任务运行时其他道都不能启动")
        pipeline._end(self.project_id, "exclusive")

    def test_lane_conflict_reports_blocked_lanes(self):
        self.assertTrue(self._begin("audio"))
        self.assertTrue(pipeline.lane_conflict(self.project_id, "audio"))
        self.assertTrue(pipeline.lane_conflict(self.project_id, "exclusive"))
        self.assertFalse(pipeline.lane_conflict(self.project_id, "image"))
        pipeline._end(self.project_id, "audio")

    def test_invalidate_skips_running_and_parallel_steps(self):
        jobs = store.list_jobs(self.project_id)
        tts_id = next(job["id"] for job in jobs if job["step"] == "tts")
        scenes_id = next(job["id"] for job in jobs if job["step"] == "scenes")
        timeline_id = next(job["id"] for job in jobs if job["step"] == "timeline")
        store.update_job(tts_id, state="succeeded", progress=100, message="done")
        store.update_job(scenes_id, state="running", progress=40, message="分镜并行执行中")

        pipeline._invalidate_downstream(self.project_id, "tts")

        states = {job["step"]: job["state"] for job in store.list_jobs(self.project_id)}
        self.assertEqual(states["scenes"], "running", "并行中的任务不能被作废")
        self.assertEqual(states["timeline"], "pending")

    def test_previous_job_blocker_ignores_parallel_lanes(self):
        from server.main import previous_job_blocker

        jobs = store.list_jobs(self.project_id)
        opening_id = next(job["id"] for job in jobs if job["step"] == "opening")
        tts_id = next(job["id"] for job in jobs if job["step"] == "tts")
        scenes = next(job for job in jobs if job["step"] == "scenes")
        store.update_job(opening_id, state="succeeded", progress=100, message="done")
        # 旁白失败：分镜（平行道）不应被阻塞
        store.update_job(tts_id, state="failed", progress=0, message="配音失败")
        self.assertIsNone(previous_job_blocker(self.project_id, scenes))
        # 时间轴（独占道）应被失败的旁白阻塞
        timeline = next(job for job in jobs if job["step"] == "timeline")
        blocker = previous_job_blocker(self.project_id, timeline)
        self.assertEqual(blocker["step"], "tts")


class ProviderSelectionTests(unittest.TestCase):
    """全局设置 -> 模板默认 -> 项目级选择，优先级从低到高。"""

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
        self.addCleanup(self.tempdir.cleanup)
        self.project = store.create_project("p-provider", "引擎切换", "sleep-story", "睡前故事", CANONICAL)

    def _resolved(self) -> dict:
        project = store.get_project(self.project["id"])
        return pipeline.resolved_providers(project, pipeline.template_for(project))

    def test_template_default_applies_without_project_choice(self):
        self.assertEqual(self._resolved()["image"], "agnes_image")
        self.assertEqual(self._resolved()["tts"], "local_cosyvoice3")

    def test_project_choice_beats_template_default(self):
        workspace.save_project_settings(self.project["id"], {"image_provider": "local_qwen_image"})
        self.assertEqual(self._resolved()["image"], "local_qwen_image")
        self.assertEqual(self._resolved()["tts"], "local_cosyvoice3", "只覆盖被选中的能力")

    def test_switching_back_follows_template_again(self):
        workspace.save_project_settings(self.project["id"], {"image_provider": "local_qwen_image"})
        workspace.save_project_settings(self.project["id"], {"image_provider": ""})
        self.assertEqual(self._resolved()["image"], "agnes_image")

    def test_unknown_choice_is_ignored(self):
        workspace.save_project_settings(self.project["id"], {"image_provider": "not_a_provider"})
        self.assertEqual(self._resolved()["image"], "agnes_image")

    def test_explicit_global_choice_beats_template_default(self):
        config = copy.deepcopy(providers.DEFAULT_CONFIG)
        config["providers"]["image"]["active"] = "local_qwen_image"
        store.set_setting("provider_config", config)
        self.assertEqual(self._resolved()["image"], "local_qwen_image")
        # 项目级选择仍然最高优先级
        workspace.save_project_settings(self.project["id"], {"image_provider": "procedural_cards"})
        self.assertEqual(self._resolved()["image"], "procedural_cards")


if __name__ == "__main__":
    unittest.main()
