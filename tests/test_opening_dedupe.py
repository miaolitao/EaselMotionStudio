#!/usr/bin/env python3
"""片头报题与正文去重：正文不得复读片头口播，正文起点要让开报题结束时间。"""

import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from server import pipeline, render, sleep_story, store, workspace


def _write_wav(path: Path, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sleep_story.SAMPLE_RATE)
        handle.writeframes(b"\x00\x00" * int(sleep_story.SAMPLE_RATE * seconds))


class DedupeBodyLeadTests(unittest.TestCase):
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
        self.project_id = "dedupe01"
        store.init_db()
        store.create_project(self.project_id, "睡前故事 · 三国所有顶级谋士中，到底谁最强", "sleep-story", "睡前栏目", [])
        self.project = store.get_project(self.project_id)
        self.topic = sleep_story.topic_text(self.project)

    def _segments(self, first_text: str):
        return [
            {"id": "s01", "index": 1, "text": first_text},
            {"id": "s02", "index": 2, "text": "你有没有过这种时候。"},
        ]

    def test_duplicated_lead_sentence_is_removed(self):
        segs = self._segments("今天咱们聊——三国所有顶级谋士中，到底谁最强。")
        cleaned = sleep_story.dedupe_body_lead(self.project, segs)
        self.assertEqual(len(cleaned), 1, "整段都是复读句应整段剔除")
        self.assertEqual(cleaned[0]["id"], "s02")
        self.assertEqual(cleaned[0]["index"], 1)

    def test_partial_duplication_keeps_remaining_text(self):
        segs = self._segments("今天咱们聊，三国所有顶级谋士中，到底谁最强。接着我们一个个说。")
        cleaned = sleep_story.dedupe_body_lead(self.project, segs)
        self.assertEqual(len(cleaned), 2)
        self.assertEqual(cleaned[0]["text"], "接着我们一个个说。")

    def test_normal_opening_is_untouched(self):
        segs = self._segments("你有没有过这种时候：手里一副不算好的牌。")
        cleaned = sleep_story.dedupe_body_lead(self.project, segs)
        self.assertEqual(cleaned, segs, "不复读报题的正文原样返回")

    def test_cleaned_segments_persist_to_segments_json(self):
        segs = self._segments("今天咱们聊——三国所有顶级谋士中，到底谁最强。")
        sleep_story.dedupe_body_lead(self.project, segs)
        saved = json.loads((workspace.project_dir(self.project_id) / "segments.json").read_text(encoding="utf-8"))
        self.assertEqual([item["id"] for item in saved], ["s02"])

    def test_different_topic_setting_uses_it_for_match(self):
        workspace.save_project_settings(self.project_id, {"opening_topic": "今天咱们聊诸葛亮和司马懿谁更厉害。"})
        segs = self._segments("今天咱们聊，诸葛亮和司马懿谁更厉害。正文开始。")
        cleaned = sleep_story.dedupe_body_lead(self.project, segs)
        self.assertEqual(cleaned[0]["text"], "正文开始。")

    def test_headline_line_is_not_read_aloud(self):
        """正文首段是标题行时整段不念：片段拼起来就是「东北王张作霖」复读。"""
        segs = [
            {"id": "s01", "index": 1, "text": "睡前历史人物志：二十六分钟带你看完东北王张作霖的一生"},
            {"id": "s02", "index": 2, "text": "钉过马掌、当过胡子，大字不识几个的张作霖，到底怎么一步步成为北洋的最高掌权人？"},
        ]
        cleaned = sleep_story.dedupe_body_lead(self.project, segs)
        self.assertEqual([item["id"] for item in cleaned], ["s02"])
        self.assertEqual(cleaned[0]["index"], 1)

    def test_spoken_hook_is_not_mistaken_for_headline(self):
        """带句末标点的口播钩子不能被当成标题行删掉。"""
        hook = "钉过马掌、当过胡子，大字不识几个的张作霖，到底怎么一步步成为北洋的最高掌权人？"
        self.assertFalse(sleep_story.looks_like_headline(hook, self.project))
        self.assertTrue(sleep_story.looks_like_headline("睡前历史人物志：二十六分钟带你看完东北王张作霖的一生", self.project))

    def test_prepare_segments_applies_dedupe_before_every_step(self):
        captured = {}
        real = sleep_story.dedupe_body_lead

        def fake(project, segs, log=None, topic=None):
            captured["topic"] = topic
            result = real(project, segs, log, topic=topic)
            captured["segs"] = result
            return result

        project = {**self.project, "script": "今天咱们聊——三国所有顶级谋士中，到底谁最强。\n\n你有没有过这种时候。"}
        with patch.object(sleep_story, "dedupe_body_lead", fake):
            segs = pipeline.prepare_segments(project, {"id": "sleep-story"})
        self.assertEqual([item["id"] for item in segs], ["s02"])
        self.assertEqual([item["id"] for item in captured["segs"]], ["s02"])
        # 去重必须按片头实际口播的那句来比，而不是按当前设置重算
        self.assertEqual(captured["topic"], self.topic)

    def test_non_sleep_template_is_untouched(self):
        project = {**self.project, "script": "第一句。\n\n第二句。"}
        segs = pipeline.prepare_segments(project, {"id": "short-drama"})
        self.assertEqual([item["text"] for item in segs], ["第一句。", "第二句。"])


class TopicTextTests(unittest.TestCase):
    """报题只念题目：栏目名（片头 tag 已交代过）和「X分钟带你看完…」包装都不念。"""

    def test_column_prefix_and_duration_wrapper_are_stripped(self):
        cases = [
            ("睡前历史人物志·东北王张作霖", "今天咱们聊，东北王张作霖。"),
            ("睡前故事篇之8分钟带你看完东北王张作霖的一生", "今天咱们聊，东北王张作霖。"),
            ("东北王张作霖", "今天咱们聊，东北王张作霖。"),
        ]
        for name, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(sleep_story.topic_text({"id": "x", "name": name}, {}), expected)

    def test_explicit_opening_topic_still_wins(self):
        project = {"id": "x", "name": "睡前历史人物志·东北王张作霖"}
        self.assertEqual(sleep_story.topic_text(project, {"opening_topic": "今天咱们聊点别的。"}), "今天咱们聊点别的。")


class TopicEndTests(unittest.TestCase):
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
        self.project_id = "topicend01"
        store.init_db()
        store.create_project(self.project_id, "测试栏目", "sleep-story", "睡前栏目", [])
        self.project = store.get_project(self.project_id)

    def test_topic_end_is_delay_plus_duration(self):
        _write_wav(workspace.project_dir(self.project_id) / "opening" / "voB_topic.wav", 5.725)
        end = sleep_story.topic_end_s(self.project)
        self.assertAlmostEqual(end, sleep_story.TOPIC_DELAY_MS / 1000 + 5.725, places=2)

    def test_missing_topic_wav_returns_none(self):
        self.assertIsNone(sleep_story.topic_end_s(self.project))


class TimelineBodyStartTests(unittest.TestCase):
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
        self.project_id = "bodystart01"
        store.init_db()
        store.create_project(self.project_id, "测试栏目", "sleep-story", "睡前栏目", [])
        self.project = store.get_project(self.project_id)
        scenes = workspace.project_dir(self.project_id) / "scenes"
        scenes.mkdir(parents=True, exist_ok=True)
        (scenes / "s01.png").write_bytes(b"png")
        self.template = {"id": "sleep-story", "name": "睡前栏目", "canvas": {"width": 960, "height": 720, "fps": 30}}
        self.segments = [{"id": "s01", "index": 1, "text": "正文内容。"}]
        self.manifest = {"segments": [{"id": "s01", "duration": 3.0, "path": "audio/s01.wav"}]}

    def _timeline(self) -> dict:
        return render.build_timeline(self.project, self.segments, self.manifest, self.template)

    def test_body_starts_at_fixed_time_without_topic(self):
        timeline = self._timeline()
        self.assertAlmostEqual(float(timeline["opening"]["end"]), sleep_story.BODY_AT_S, places=2)

    def test_body_waits_for_topic_to_finish(self):
        _write_wav(workspace.project_dir(self.project_id) / "opening" / "voB_topic.wav", 5.725)
        timeline = self._timeline()
        expected = sleep_story.TOPIC_DELAY_MS / 1000 + 5.725 + 0.25
        self.assertGreaterEqual(float(timeline["opening"]["end"]), expected - 0.01)
        self.assertAlmostEqual(float(timeline["segments"][0]["start"]), float(timeline["opening"]["end"]), places=2)


if __name__ == "__main__":
    unittest.main()
