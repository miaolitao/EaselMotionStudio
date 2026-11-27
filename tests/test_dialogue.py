#!/usr/bin/env python3

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import dialogue, segments, workspace

SCRIPT = "甲：你终于来了。\n\n乙：我等了很久。"


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.patcher = patch.object(workspace, "PROJECTS_DIR", Path(self.tempdir.name))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.project = {
            "id": "p1",
            "name": "对白测试",
            "template_id": "short-drama",
            "template_name": "短剧 / 对话片",
            "script": SCRIPT,
        }
        self.template = {
            "id": "short-drama",
            "name": "短剧 / 对话片",
            "canvas": {"width": 1080, "height": 1920, "fps": 30},
        }

    def test_parse_speakers_from_labeled_script(self):
        lines = dialogue.parse_lines(segments.segment_text(SCRIPT))
        self.assertEqual([line["speaker"] for line in lines], ["甲", "乙"])
        self.assertEqual(lines[0]["text"], "你终于来了。")
        self.assertEqual(lines[1]["text"], "我等了很久。")

    def test_unlabeled_script_has_no_speaker_before_cast_assignment(self):
        lines = dialogue.parse_lines(segments.segment_text("只有旁白的一句。"))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["speaker"], "")

    def test_build_cast_and_dialogue_writes_annotated_artifacts(self):
        segs = segments.segment_text(SCRIPT)

        def fake_card(project, template, character, log=None):
            path = workspace.project_dir(project["id"]) / "cast" / f"{character['id']}.png"
            path.write_bytes(b"fake-png")
            return str(path)

        with patch.object(dialogue.visuals, "build_cast_card", side_effect=fake_card):
            cast = dialogue.build_cast(self.project, segs, self.template)
            result = dialogue.build_dialogue(self.project, segs, self.template)

        self.assertEqual([item["name"] for item in cast["characters"]], ["甲", "乙"])
        self.assertNotEqual(cast["characters"][0]["voice"], cast["characters"][1]["voice"])
        self.assertTrue(all("(" in item["voice"] or item["voice"] == "Sinji" for item in cast["characters"]))
        self.assertEqual([item["text"] for item in result["segments"]], ["你终于来了。", "我等了很久。"])
        self.assertEqual([item["speaker"] for item in result["segments"]], ["甲", "乙"])
        self.assertEqual([item["voice"] for item in result["segments"]], [
            cast["characters"][0]["voice"],
            cast["characters"][1]["voice"],
        ])
        self.assertEqual(result["speaker_count"], 2)

        root = workspace.project_dir("p1")
        for relative in ("cast/cast.json", "cast/甲.png", "cast/乙.png", "dialogue/dialogue.json", "segments.json"):
            self.assertTrue((root / relative).is_file(), f"缺少产物：{relative}")
        self.assertEqual(dialogue.load_segments("p1"), result["segments"])



class MarkerAnchorTests(unittest.TestCase):
    def test_midline_marker_is_not_a_speaker(self):
        lines = dialogue.parse_lines([{"id": "s1", "text": "今晚先提醒一句，注意：明晚同一时间收听。"}])
        self.assertEqual(lines[0]["speaker"], "")
        self.assertIn("提醒", lines[0]["text"])

    def test_line_start_marker_still_works(self):
        lines = dialogue.parse_lines([{"id": "s1", "text": "甲：你好。\n乙：好久不见。"}])
        self.assertEqual([line["speaker"] for line in lines], ["甲", "乙"])


if __name__ == "__main__":
    unittest.main()
