#!/usr/bin/env python3
"""分镜提示词体系：主题+风格自动生成、分镜自定义覆盖、面板接口、带词重生成。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import imagery, main, store, workspace


class PromptTestBase(unittest.TestCase):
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
        self.project_id = "prompt-1"
        store.create_project(self.project_id, "三国谋士论", "sleep-story", "助眠故事", ["scenes"])
        self.project = store.get_project(self.project_id)
        self.segment = {"id": "s01", "index": 1, "text": "诸葛亮羽扇纶巾，立于江畔夜色中", "character_count": 14, "warning": None}
        self.root = workspace.ensure_project(self.project, [self.segment])

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)


class BuildPromptTests(PromptTestBase):
    def test_prompt_is_style_scene_compose_negative(self):
        """新版三段式：风格 → 画面内容 → 构图约束 → avoid 负面词（沿用旧版 Easel 的配方骨架）。"""
        template = {"id": "sleep-story", "image_style": "水墨风格"}
        prompt = imagery.build_prompt(self.project, self.segment, template, {})
        self.assertIn("水墨风格", prompt, "模板风格必须进提示词且在首行")
        self.assertIn("诸葛亮羽扇纶巾", prompt, "分镜画面必须进提示词")
        self.assertIn(imagery.DEFAULT_IMAGE_COMPOSE, prompt, "构图约束必须进提示词")
        self.assertIn(f"{imagery.NEGATIVE_LABEL}{imagery.DEFAULT_IMAGE_NEGATIVE}", prompt,
                      "负面词要以「避免出现：」进提示词")
        self.assertNotIn("视频主题", prompt, "不再拼元话语，避免稀释风格权重")
        self.assertNotIn("整体视觉风格", prompt)

    def test_default_recipe_is_chinese(self):
        """配方默认中文：面板里看到的就是发给模型的原文，不能一半中文标签一半英文内容。"""
        self.assertIn("水墨", imagery.DEFAULT_IMAGE_STYLE)
        self.assertIn("避免出现：", imagery.NEGATIVE_LABEL)
        prompt = imagery.build_prompt(self.project, self.segment, {}, {})
        self.assertNotIn("avoid:", prompt, "负面词标签已改中文，不该再出现 avoid:")
        self.assertIn(imagery.NEGATIVE_LABEL, prompt)

    def test_template_compose_and_negative_used(self):
        template = {
            "id": "sleep-story",
            "image_style": "水墨风格",
            "image_compose": "face in center, empty sky above",
            "image_negative": "text, watermark",
        }
        prompt = imagery.build_prompt(self.project, self.segment, template, {})
        self.assertIn("face in center, empty sky above", prompt)
        self.assertIn(f"{imagery.NEGATIVE_LABEL}text, watermark", prompt)

    def test_project_compose_overrides_template(self):
        workspace.save_project_settings(self.project_id, {"image_compose": "侧脸剪影，右侧留白"})
        prompt = imagery.build_prompt(self.project, self.segment, {"id": "sleep-story", "image_compose": "模板构图"}, {})
        self.assertIn("侧脸剪影，右侧留白", prompt)
        self.assertNotIn("模板构图", prompt)

    def test_subject_stays_short(self):
        long_text = "夜色沉沉。" * 80
        segment = {"id": "s09", "index": 9, "text": long_text, "character_count": len(long_text), "warning": None}
        prompt = imagery.build_prompt(self.project, segment, {}, {})
        subject_line = next(line for line in prompt.splitlines() if line.startswith("画面内容："))
        self.assertLessEqual(len(subject_line), imagery.SUBJECT_LIMIT + 8, "画面内容要压成一句，别把整段旁白塞进去")

    def test_auto_prompt_ignores_custom_override(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "完全自定义的画面"})
        auto = imagery._auto_prompt(self.project, self.segment, {}, {})
        self.assertNotIn("完全自定义的画面", auto)
        self.assertIn("诸葛亮羽扇纶巾", auto)

    def test_project_style_overrides_template_style(self):
        workspace.save_project_settings(self.project_id, {"image_style": "赛博朋克霓虹风"})
        prompt = imagery.build_prompt(self.project, self.segment, {"id": "sleep-story", "image_style": "水墨风格"}, {})
        self.assertIn("赛博朋克霓虹风", prompt)
        self.assertNotIn("水墨风格", prompt)

    def test_falls_back_to_default_style(self):
        prompt = imagery.build_prompt(self.project, self.segment, {}, {})
        self.assertIn(imagery.DEFAULT_IMAGE_STYLE, prompt)

    def test_segment_override_wins_over_everything(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "一盏孤灯照旧书桌"})
        prompt = imagery.build_prompt(self.project, self.segment, {"id": "x", "image_style": "水墨"}, {})
        self.assertIn("一盏孤灯照旧书桌", prompt)
        self.assertNotIn("三国谋士论", prompt, "自定义提示词是完整替换，不再拼自动段")

    def test_prompt_suffix_appended_to_override(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "一盏孤灯照旧书桌"})
        prompt = imagery.build_prompt(self.project, self.segment, {}, {"prompt_suffix": "4k 超清"})
        self.assertIn("4k 超清", prompt)

    def test_build_scene_prompts_marks_custom(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "自定义画面"})
        segments = [self.segment, {"id": "s02", "index": 2, "text": "月落江心", "character_count": 4, "warning": None}]
        entries = imagery.build_scene_prompts(self.project, segments, {}, {})
        self.assertTrue(entries[0]["custom"])
        self.assertFalse(entries[1]["custom"])


class OverridePersistenceTests(PromptTestBase):
    def test_save_and_load_roundtrip(self):
        saved = imagery.save_prompt_overrides(self.project_id, {"s01": "词 A", "s02": "  "})
        self.assertEqual(saved, {"s01": "词 A"}, "空串不落盘")
        path = self.root / "images" / "prompts.json"
        self.assertTrue(path.is_file())
        self.assertEqual(imagery.load_prompt_overrides(self.project_id), {"s01": "词 A"})

    def test_empty_overrides_remove_file(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "词 A"})
        imagery.save_prompt_overrides(self.project_id, {})
        self.assertFalse((self.root / "images" / "prompts.json").exists())
        self.assertEqual(imagery.load_prompt_overrides(self.project_id), {})

    def test_reset_ids_drop_override(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "词 A", "s02": "词 B"})
        saved = imagery.save_prompt_overrides(self.project_id, {}, reset_ids=["s01"])
        self.assertEqual(saved, {"s02": "词 B"}, "重置只清指定分镜，其他不动")

    def test_override_survives_disk_roundtrip(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "重启后仍在"})
        raw = json.loads((self.root / "images" / "prompts.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["s01"], "重启后仍在")


class RegenerateWithPromptTests(PromptTestBase):
    def _agnes_config(self):
        return {"providers": {"image": {"active": "agnes-image", "agnes-image": {"type": "agnes"}}}}

    def test_prompt_saved_before_regeneration(self):
        captured = {}

        def fake_agnes(project, segments, template, config, root, log):
            captured["segment"] = segments[0]
            (root / "images" / "generated" / f"{segments[0]['id']}.png").write_bytes(b"fresh")

        (self.root / "images" / "generated").mkdir(parents=True, exist_ok=True)
        with patch.object(imagery, "_agnes_images", fake_agnes):
            imagery.regenerate_scene_image(
                self.project, self.segment, {}, self._agnes_config(), lambda *_: None,
                prompt="雪山孤峰，一具古钟半埋雪中",
            )
        self.assertEqual(imagery.load_prompt_overrides(self.project_id), {"s01": "雪山孤峰，一具古钟半埋雪中"})
        prompt = imagery.build_prompt(self.project, self.segment, {}, {})
        self.assertIn("雪山孤峰", prompt, "下次生成直接复用这份自定义词")


class SceneApiTests(PromptTestBase):
    def test_scene_entries_attach_prompt(self):
        workspace.save_project_settings(self.project_id, {"image_style": "胶片颗粒风"})
        entries = main.scene_entries(self.project)
        self.assertIn("胶片颗粒风", entries[0]["prompt"])
        self.assertFalse(entries[0]["custom_prompt"])

    def test_scene_entries_reflect_custom_prompt(self):
        imagery.save_prompt_overrides(self.project_id, {"s01": "手写提示词"})
        entries = main.scene_entries(self.project)
        self.assertEqual(entries[0]["prompt"], "手写提示词")
        self.assertTrue(entries[0]["custom_prompt"])


class PromptEditorMarkupTests(unittest.TestCase):
    """前端面板：配方三栏（风格/构图/负面词）可看可改，单镜可重置，没图时也能进。"""

    def setUp(self):
        self.source = (Path(__file__).resolve().parents[1] / "app" / "app.js").read_text(encoding="utf-8")

    def test_panel_single_scroll_area(self):
        """只有一个滚动区（弹窗主体），分镜列表自己不再滚一层。"""
        css = (Path(__file__).resolve().parents[1] / "app" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".prompt-editor-body {", css)
        body_block = css.split(".prompt-editor-body {", 1)[1].split("}", 1)[0]
        self.assertIn("overflow-y: auto", body_block)
        rows_block = css.split(".prompt-rows {", 1)[1].split("}", 1)[0]
        self.assertNotIn("overflow-y", rows_block, "分镜列表自己滚会让滚动条套娃，只留外面一层")
        self.assertIn("repeat(2", rows_block, "宽屏分镜排两列，一屏看到更多")

    def test_jump_chips_present(self):
        self.assertIn('data-jump=', self.source)
        self.assertIn('class="prompt-jump"', self.source)

    def test_three_formula_fields_present(self):
        for marker in ('id="prompt-style-input"', 'id="prompt-compose-input"', 'id="prompt-negative-input"'):
            self.assertIn(marker, self.source, f"缺少配方输入框 {marker}")

    def test_reset_and_template_buttons_present(self):
        self.assertIn('data-role="reset-row"', self.source)
        self.assertIn('data-role="use-template"', self.source)
        self.assertIn("reset,", self.source, "保存时要带上 reset 列表，才能清掉单镜覆盖")

    def test_prompt_visible_before_images_exist(self):
        self.assertIn("还没有分镜图 · 生成前先看一眼每张图用的提示词", self.source,
                      "没生成图的时候也要能看到提示词入口")


if __name__ == "__main__":
    unittest.main()
