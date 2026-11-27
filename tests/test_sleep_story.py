#!/usr/bin/env python3
"""Sleep-story specific coverage for the column reproduction pipeline."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import pipeline, providers, sleep_story, store, workspace


class SleepStoryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name)
        self.patches = [
            patch.object(workspace, "PROJECTS_DIR", root / "projects"),
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        self.project = {
            "id": "sleep-test",
            "name": "苏东坡的失眠夜",
            "template_id": "sleep-story",
            "template_name": "睡前故事",
            "script": "第一句。\n\n第二句。",
        }
        self.template = {
            "id": "sleep-story",
            "name": "睡前故事",
            "canvas": {"width": 960, "height": 720, "fps": 30},
            "providers": {"tts": "cosyvoice3", "image": "qwen_image_2_1", "asr": "whisper_int8"},
        }

    def test_template_provider_override(self):
        with patch.object(pipeline, "get_setting", return_value=providers.DEFAULT_CONFIG):
            config = pipeline.provider_config(self.project, self.template)
        self.assertEqual(config["providers"]["tts"]["active"], "local_cosyvoice3")
        self.assertEqual(config["providers"]["image"]["active"], "agnes_image")
        self.assertEqual(config["providers"]["asr"]["active"], "local_whisper")

    def test_build_opening_writes_fixed_tracks(self):
        def fake_synthesize(text, config, output, log=None, settings=None):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"fake-wav")
            return {"provider": "fake", "path": str(output), "duration": 3.6}

        workspace.save_project_settings(self.project["id"], {"opening_topic": "今天咱们聊，苏东坡。"})
        with patch.object(sleep_story.audio, "synthesize_to", side_effect=fake_synthesize):
            tracks = sleep_story.build_opening(self.project, self.template, providers.DEFAULT_CONFIG)
        self.assertEqual(tracks["body_at_s"], 8.36)
        self.assertEqual([item["delay_ms"] for item in tracks["tracks"]], [40, 1520, 3600])
        self.assertEqual([item["gain"] for item in tracks["tracks"]], [2.5, 2.0, 2.0])
        root = workspace.project_dir(self.project["id"])
        self.assertTrue((root / "opening" / "opening_tracks.json").is_file())
        self.assertTrue((root / "opening" / "voB_topic.wav").is_file())
        self.assertTrue((root / "opening" / "verify.json").is_file())

    def test_split_cues_are_short_and_weighted(self):
        text = "这是一个很长的句子，用来验证字幕会被切分到十八字以内，并且时间不会超出原段落。"
        cues = sleep_story.split_cues(text, 8.36, 10.0)
        self.assertTrue(cues)
        self.assertTrue(all(len(cue[2]) <= sleep_story.SUBTITLE_MAX for cue in cues))
        self.assertAlmostEqual(cues[0][0], 8.36, places=2)
        self.assertLessEqual(cues[-1][1], 18.36)

    def test_pinyin_similarity_handles_missing_dependency(self):
        score, method = sleep_story.pinyin_similarity("苏东坡", "苏东坡")
        self.assertEqual(score, 1.0)
        self.assertIn(method, ("pinyin", "character_fallback"))


if __name__ == "__main__":
    unittest.main()
