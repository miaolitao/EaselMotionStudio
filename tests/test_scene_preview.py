#!/usr/bin/env python3
"""分镜预览与单张重生成：列表接口、重生成守卫、scenes 卡与时间轴一致性。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import imagery, main, store, workspace


class SceneApiTests(unittest.TestCase):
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
        self.project_id = "scene-preview-1"
        store.create_project(self.project_id, "预览项目", "sleep-story", "助眠故事", ["opening", "tts", "scenes"])
        self.project = store.get_project(self.project_id)
        segments = [
            {"id": "s01", "index": 1, "text": "夜色沉下来", "character_count": 6, "warning": None},
            {"id": "s02", "index": 2, "text": "月光落在窗台", "character_count": 6, "warning": None},
        ]
        root_dir = workspace.ensure_project(self.project, segments)
        (root_dir / "images" / "generated").mkdir(parents=True, exist_ok=True)
        (root_dir / "images" / "generated" / "s01.png").write_bytes(b"fake-png")
        self.root = root_dir

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_scene_entries_lists_generated_images_with_cache_busting(self):
        entries = main.scene_entries(self.project)
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["id"], "s01")
        self.assertEqual(first["source"], "generated")
        self.assertIn("/media/", first["image_url"])
        self.assertIn("?v=", first["image_url"])
        self.assertIsNone(entries[1]["image_url"])
        self.assertIsNone(entries[1]["source"])

    def test_project_segments_falls_back_to_script_split(self):
        store.update_project_script(self.project_id, "第一句。第二句。")
        updated = store.get_project(self.project_id)
        (self.root / "segments.json").unlink()  # 老项目没有落盘分段，回退到按文稿现切
        segments = main.project_segments(updated)
        self.assertEqual([item["id"] for item in segments], ["s01"], "同段短句合并为一段")


class RegenerateSceneTests(unittest.TestCase):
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
        self.project_id = "regen-1"
        store.create_project(self.project_id, "重生成项目", "sleep-story", "助眠故事", ["scenes"])
        self.project = store.get_project(self.project_id)
        self.segment = {"id": "s01", "index": 1, "text": "夜色沉下来", "character_count": 6, "warning": None}
        self.root = workspace.ensure_project(self.project, [self.segment])
        (self.root / "images" / "generated").mkdir(parents=True, exist_ok=True)

    def _agnes_config(self):
        return {"providers": {"image": {"active": "agnes-image", "agnes-image": {"type": "agnes"}}}}

    def test_procedural_provider_is_rejected(self):
        with self.assertRaises(imagery.ImageError) as ctx:
            imagery.regenerate_scene_image(
                self.project, self.segment, {}, {"providers": {"image": {"active": "procedural_cards"}}}, lambda *_: None
            )
        self.assertIn("程序化", str(ctx.exception))

    def test_user_image_is_protected(self):
        (self.root / "images" / "s01.png").write_bytes(b"user-png")
        with self.assertRaises(imagery.ImageError) as ctx:
            imagery.regenerate_scene_image(self.project, self.segment, {}, self._agnes_config(), lambda *_: None)
        self.assertIn("手动导入", str(ctx.exception))

    def test_agnes_regeneration_writes_fresh_image_and_syncs_card(self):
        def fake_agnes(project, segments, template, config, root, log):
            (root / "images" / "generated" / f"{segments[0]['id']}.png").write_bytes(b"fresh-png")

        card = self.root / "scenes" / "s01.png"
        card.write_bytes(b"old-procedural-card")
        with patch.object(imagery, "_agnes_images", fake_agnes):
            result = imagery.regenerate_scene_image(
                self.project, self.segment, {}, self._agnes_config(), lambda *_: None
            )
        self.assertEqual(result["id"], "s01")
        self.assertEqual((self.root / "images" / "generated" / "s01.png").read_bytes(), b"fresh-png")
        self.assertEqual(card.read_bytes(), b"fresh-png", "旧时间轴引用的 scenes 卡要同步成新图")

    def test_comfyui_regeneration_uses_random_seed(self):
        captured = {}

        def fake_comfyui(project, segments, template, config, root, log, seed=None):
            captured["seed"] = seed
            (root / "images" / "generated" / f"{segments[0]['id']}.png").write_bytes(b"fresh-png")

        with patch.object(imagery, "_comfyui_images", fake_comfyui):
            imagery.regenerate_scene_image(
                self.project, self.segment, {},
                {"providers": {"image": {"active": "comfyui", "comfyui": {"type": "comfyui"}}}},
                lambda *_: None,
            )
        self.assertIsNotNone(captured["seed"], "重生成必须换 seed，否则同提示词出同一张图")
        self.assertGreaterEqual(captured["seed"], 1)
        self.assertLessEqual(captured["seed"], 0x7FFFFFFF)

    def test_missing_output_raises(self):
        with patch.object(imagery, "_agnes_images", lambda *args, **kwargs: None):
            with self.assertRaises(imagery.ImageError):
                imagery.regenerate_scene_image(self.project, self.segment, {}, self._agnes_config(), lambda *_: None)


if __name__ == "__main__":
    unittest.main()
