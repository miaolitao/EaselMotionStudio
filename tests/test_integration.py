#!/usr/bin/env python3
"""Workflow contract and end-to-end integration coverage for all templates."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import pipeline, store, workspace

try:
    import numpy  # noqa: F401
    from PIL import Image  # noqa: F401
    HAS_IMAGING = True
except ImportError:
    HAS_IMAGING = False

SCRIPT = "集成测试第一句。\n\n集成测试第二句。"
SHORT_DRAMA_SCRIPT = "甲：你终于来了。\n\n乙：我等了很久。"


class WorkflowContractTests(unittest.TestCase):
    def test_step_dependencies_are_satisfied(self):
        for template in pipeline.TEMPLATES["templates"]:
            steps = template["workflow"]
            with self.subTest(template=template["id"]):
                if "mux" in steps:
                    self.assertIn("render", steps, "mux 前必须有 render")
                if "render" in steps:
                    self.assertIn("timeline", steps, "render 前必须有 timeline")
                if "timeline" in steps:
                    self.assertIn("tts", steps, "timeline 前必须有 tts")
                if "tts" in steps and "timeline" in steps:
                    self.assertLess(steps.index("tts"), steps.index("timeline"))
                if "timeline" in steps and "render" in steps:
                    self.assertLess(steps.index("timeline"), steps.index("render"))
                if "render" in steps and "mux" in steps:
                    self.assertLess(steps.index("render"), steps.index("mux"))


class TemplateIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tempdir.cleanup)
        root = Path(cls.tempdir.name)
        # 端到端测试必须离线可跑：抹掉模板的引擎推荐，让全局默认（程序化分镜 + 系统语音）生效，
        # 否则每个模板都会调用 agnes 云端生图，既慢又消耗额度。
        offline = copy.deepcopy(pipeline.TEMPLATES)
        for template in offline["templates"]:
            template["providers"] = {}
        cls.patches = [
            patch.object(workspace, "PROJECTS_DIR", root / "projects"),
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(pipeline, "TEMPLATES", offline),
        ]
        for patcher in cls.patches:
            patcher.start()
            cls.addClassCleanup(patcher.stop)
        store.init_db()

    def _run_template(self, template):
        project_id = f"it-{template['id']}"
        store.create_project(
            project_id,
            template["name"],
            template["id"],
            template["name"],
            template["workflow"],
        )
        script = SHORT_DRAMA_SCRIPT if template["id"] == "short-drama" else SCRIPT
        store.update_project_script(project_id, script)
        store.create_jobs(project_id, template["workflow"])

        ok = pipeline.run_project(project_id)
        jobs = store.list_jobs(project_id)
        failed = [f"{job['step']}: {job['message']}" for job in jobs if job["state"] != "succeeded"]
        self.assertTrue(ok, f"{template['id']} 管线失败：{failed}")
        self.assertFalse(failed, f"{template['id']} 存在失败步骤：{failed}")

        root = workspace.project_dir(project_id)
        for relative in ("audio/manifest.json", "timeline.json", "output/final.mp4", "qc/report.json"):
            self.assertTrue((root / relative).is_file(), f"{template['id']} 缺少产物：{relative}")

        timeline = json.loads((root / "timeline.json").read_text(encoding="utf-8"))
        self.assertEqual(len(timeline["segments"]), 2)
        self.assertGreater(timeline["duration"], 0)

        if template["id"] == "short-drama":
            cast_data = json.loads((root / "cast" / "cast.json").read_text(encoding="utf-8"))
            dialogue_data = json.loads((root / "dialogue" / "dialogue.json").read_text(encoding="utf-8"))
            self.assertEqual([item["name"] for item in cast_data["characters"]], ["甲", "乙"])
            for relative in ("cast/甲.png", "cast/乙.png"):
                self.assertTrue((root / relative).is_file(), f"缺少产物：{relative}")
            self.assertEqual([line["speaker"] for line in dialogue_data["lines"]], ["甲", "乙"])
            self.assertEqual([item["speaker"] for item in timeline["segments"]], ["甲", "乙"])
            self.assertEqual([item["text"] for item in timeline["segments"]], ["你终于来了。", "我等了很久。"])
            for item in timeline["segments"]:
                self.assertFalse(item["subtitle"].startswith(f"{item['speaker']}：{item['speaker']}："))
            manifest = json.loads((root / "audio" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                [item["voice"] for item in manifest["segments"]],
                [item["voice"] for item in cast_data["characters"]],
            )
            self.assertTrue(all(item["duration"] > 0.5 for item in manifest["segments"]))

        report = json.loads((root / "qc/report.json").read_text(encoding="utf-8"))
        self.assertEqual(report.get("status"), "pass", f"{template['id']} QC 未通过")

        if template["id"] == "sleep-story":
            tracks = json.loads((root / "opening" / "opening_tracks.json").read_text(encoding="utf-8"))
            self.assertEqual(tracks["body_at_s"], 8.36)
            self.assertEqual([item["delay_ms"] for item in tracks["tracks"]], [40, 1520, 3600])
            tts_report = json.loads((root / "tts_report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(tts_report), len(timeline["segments"]))
            self.assertTrue(all(item["ok"] for item in tts_report))
            self.assertEqual(timeline["segments"][0]["start"], 8.36)
            self.assertEqual(timeline["ending_hold"], 12.0)
            self.assertTrue(timeline["cues"])
            self.assertTrue(timeline["shots"])
            # 14 项画面/音频检查 + 2 项门禁（正文不复读报题、旁白逐段完整）
            self.assertEqual(len(report["checks"]), 16)
            gate_labels = {item["label"] for item in report["checks"]}
            self.assertTrue({"正文不复读报题", "旁白逐段完整"} <= gate_labels)

        if "publish_pack" in template["workflow"]:
            for relative in (
                "publish/metadata.json",
                "publish/copy.md",
                "publish/cover.png",
                "publish/publish_pack.zip",
            ):
                self.assertTrue((root / relative).is_file(), f"{template['id']} 缺少发布产物：{relative}")
            if template["id"] == "sleep-story":
                for relative in ("publish/cover_douyin.png", "publish/cover_kuaishou.png",
                                 "publish/publish_douyin.txt", "publish/publish_kuaishou.txt",
                                 "publish/collection.md"):
                    self.assertTrue((root / relative).is_file(), f"缺少发布产物：{relative}")
                metadata = json.loads((root / "publish" / "metadata.json").read_text(encoding="utf-8"))
                self.assertEqual(metadata["tags"][:2], ["睡前故事", "助眠"])
                self.assertIn("内容由 AI 生成", metadata["ai_declaration"])

    def test_all_templates_render_end_to_end(self):
        for template in pipeline.TEMPLATES["templates"]:
            with self.subTest(template=template["id"]):
                if template["id"] == "sleep-story" and not HAS_IMAGING:
                    self.skipTest("缺少 Pillow/numpy，跳过睡前故事端到端渲染")
                self._run_template(template)


if __name__ == "__main__":
    unittest.main()
