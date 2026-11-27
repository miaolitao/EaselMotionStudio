#!/usr/bin/env python3
"""The catalog is what turns "type a model name" into "pick one".

These tests cover the parsing that has no network dependency: the `say -v ?`
column format (which changes depending on name length) and the cache contract.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

import catalog  # noqa: E402

# 真机上这两行的分隔空格数不一样：名字越长，say 只留一个空格对齐。
SAY_OUTPUT = [
    "Eddy (中文（中国大陆）)     zh_CN    # 你好！我叫Eddy。",
    "Tingting (中文（中国大陆）) zh_CN    # 你好！我叫婷婷。",
    "Sinji                    zh_HK    # 你好！我叫善怡。",
    "Samantha                 en_US    # Hello, my name is Samantha.",
    "Albert                   en_US    # Hello! My name is Albert.",
]


class VoiceLineTests(unittest.TestCase):
    def test_parses_single_and_multi_space_separators(self):
        short = catalog.VOICE_LINE.match(SAY_OUTPUT[0].strip())
        tight = catalog.VOICE_LINE.match(SAY_OUTPUT[1].strip())
        self.assertIsNotNone(short, "多空格对齐的行应该能解析")
        self.assertIsNotNone(tight, "只隔一个空格的长名字行也必须能解析")
        self.assertEqual(short.group("name"), "Eddy (中文（中国大陆）)")
        self.assertEqual(tight.group("name"), "Tingting (中文（中国大陆）)")
        self.assertEqual(tight.group("locale"), "zh_CN")
        self.assertEqual(tight.group("sample"), "你好！我叫婷婷。")

    def test_english_lines_are_filtered_out_by_locale(self):
        zh = []
        for line in SAY_OUTPUT:
            match = catalog.VOICE_LINE.match(line.strip())
            self.assertIsNotNone(match, f"解析失败：{line}")
            locale = match.group("locale")
            if locale.lower().startswith(("zh", "cmn")):
                zh.append(match.group("name"))
        self.assertIn("Tingting (中文（中国大陆）)", zh)
        self.assertNotIn("Samantha", zh)


class SnapshotTests(unittest.TestCase):
    def tearDown(self):
        catalog.clear_cache()

    def test_cache_reuses_result_until_cleared(self):
        calls = []
        original = catalog.build
        catalog.build = lambda config: calls.append(1) or {"marker": len(calls)}
        try:
            first = catalog.snapshot({})
            second = catalog.snapshot({})
            self.assertIs(first, second, "TTL 内应该复用同一份结果")
            self.assertEqual(len(calls), 1)
            self.assertEqual(catalog.snapshot({}, refresh=True)["marker"], 2)
            self.assertEqual(len(calls), 2)
        finally:
            catalog.build = original

    def test_snapshot_has_a_slot_for_every_engine(self):
        data = catalog.build({})
        self.assertIn("system_tts", data["tts"])
        self.assertIn("workflows", data["tts"]["local_cosyvoice3"])
        self.assertIn("unets", data["image"]["local_qwen_image"])
        self.assertIn("text_models", data["text"]["chat_llm"])
        self.assertIn("installed", data["asr"]["local_whisper"])

    def test_workflow_files_are_plain_stems(self):
        stems = catalog.workflow_files()
        self.assertTrue(stems, "workflows/ 里应该有工作流")
        self.assertTrue(all("/" not in stem and not stem.endswith(".json") for stem in stems))


if __name__ == "__main__":
    unittest.main()
