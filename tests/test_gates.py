#!/usr/bin/env python3
"""出片门禁：正文不复读片头、旁白逐段完整——两条都必须由机器在出片前判死。

这两类问题各出过一次：报题念了「东北王」正文又来一遍；某段旁白只念到
「到底怎么一步步」就断了。修 bug 不够，得让「再坏一次」根本进不了成片，
所以这里测的是闸口本身：拦不拦、拦得准不准、误不误伤正常内容。
"""

import json
import math
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from server import audio, gate, sleep_story, store, workspace

RATE = 48000


def _write_tone(path: Path, seconds: float, freq: float = 440.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(RATE * seconds)
    samples = [int(16000 * math.sin(2 * math.pi * freq * i / RATE)) for i in range(frames)]
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(b"".join(int(sample).to_bytes(2, "little", signed=True) for sample in samples))


class GateCase(unittest.TestCase):
    project_id = "gate01"
    name = "睡前历史人物志·东北王张作霖"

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
        store.init_db()
        store.create_project(self.project_id, self.name, "sleep-story", "睡前栏目", [])
        self.project = store.get_project(self.project_id)
        self.root = workspace.project_dir(self.project_id)
        self.topic = sleep_story.topic_text(self.project)

    def _manifest(self, entries: list[dict]) -> None:
        payload = {"provider": "local_cosyvoice3", "segments": entries}
        target = self.root / "audio" / "manifest.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload), encoding="utf-8")

    def _segment(self, seg_id: str, text: str, seconds: float) -> dict:
        path = self.root / "audio" / f"{seg_id}.wav"
        _write_tone(path, seconds)
        return {"id": seg_id, "text": text, "path": str(path), "duration": seconds}


class LeadGateTests(GateCase):
    """文案闸口：正文开头不得复读片头报题。"""

    def test_spoken_topic_prefers_recorded_opening_text(self):
        """片头已经合成过时，以它实际念的文本为准，不按当前设置重算。"""
        opening = self.root / "opening"
        opening.mkdir(parents=True, exist_ok=True)
        (opening / "opening_tracks.json").write_text(
            json.dumps({"topic_text": "今天咱们聊，少帅张学良。"}), encoding="utf-8"
        )
        self.assertEqual(gate.spoken_topic(self.project), "今天咱们聊，少帅张学良。")

    def test_duplicate_lead_is_dropped_by_gate(self):
        segments = [
            {"id": "s01", "index": 1, "text": "今天咱们聊，东北王张作霖。"},
            {"id": "s02", "index": 2, "text": "钉过马掌、当过胡子，他到底怎么一步步起来的？"},
        ]
        cleaned = gate.prepare_body(self.project, segments)
        self.assertEqual([item["id"] for item in cleaned], ["s02"])

    def test_headline_line_is_dropped(self):
        segments = [
            {"id": "s01", "index": 1, "text": "睡前人物志 东北王"},
            {"id": "s02", "index": 2, "text": "钉过马掌、当过胡子，他到底怎么一步步起来的？"},
        ]
        cleaned = gate.prepare_body(self.project, segments)
        self.assertEqual([item["id"] for item in cleaned], ["s02"])

    def test_conflict_that_cannot_be_repaired_fails_loudly(self):
        """整段文稿开头就是报题复读——削不掉就必须失败，不能静默改坏正文。"""
        segments = [{"id": "s01", "index": 1, "text": "今天咱们聊，东北王张作霖。"}]
        with self.assertRaises(gate.GateError) as caught:
            gate.prepare_body(self.project, segments)
        self.assertIn("片头报题", str(caught.exception))

    def test_naming_the_subject_is_not_a_repeat(self):
        """正文提到人名是正常叙述（「东北王张作霖，1883年生在奉天」），不能误删。"""
        segments = [
            {"id": "s01", "index": 1, "text": "东北王张作霖，1883年生在奉天海城。"},
            {"id": "s02", "index": 2, "text": "他从小家里穷得叮当响。"},
        ]
        cleaned = gate.prepare_body(self.project, segments)
        self.assertEqual([item["id"] for item in cleaned], ["s01", "s02"])

    def test_normal_hook_passes_without_touching_text(self):
        hook = "钉过马掌、当过胡子，大字不识几个的张作霖，到底怎么一步步成为北洋的最高掌权人？"
        segments = [{"id": "s01", "index": 1, "text": hook}]
        cleaned = gate.prepare_body(self.project, segments)
        self.assertEqual(cleaned[0]["text"], hook)
        self.assertEqual(gate.lead_conflicts(self.project, cleaned), [])


class NarrationGateTests(GateCase):
    """旁白闸口：文件在、文本对得上、念完了。"""

    def test_complete_narration_passes(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"  # 28 字
        self._manifest([self._segment("s01", text, 7.0)])
        gate.assert_narration(self.project, [{"id": "s01", "text": text}])

    def test_truncated_segment_is_a_defect(self):
        """同一句话只给了 2.5s——听到的就是「话说一半」。"""
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 2.5)])
        issues = gate.narration_defects(self.project, [{"id": "s01", "text": text}])
        self.assertEqual(len(issues), 1)
        self.assertIn("吞字", issues[0]["reason"])

    def test_truncated_segment_blocks_tts_step(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 2.5)])
        with self.assertRaises(gate.GateError) as caught:
            gate.assert_narration(self.project, [{"id": "s01", "text": text}])
        self.assertIn("s01", str(caught.exception))

    def test_missing_audio_is_a_defect(self):
        self._manifest([])
        issues = gate.narration_defects(self.project, [{"id": "s01", "text": "随便一句话。"}])
        self.assertEqual(issues[0]["reason"], "缺少旁白音频")

    def test_stale_audio_for_removed_segment_is_a_defect(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 7.0), self._segment("s99", "旧的一段。", 2.0)])
        issues = gate.narration_defects(self.project, [{"id": "s01", "text": text}])
        self.assertTrue(any("多出" in item["reason"] for item in issues))

    def test_edited_text_after_tts_is_a_defect(self):
        self._manifest([self._segment("s01", "原来的文案内容在这里。", 3.0)])
        issues = gate.narration_defects(self.project, [{"id": "s01", "text": "改过的文案内容在这里。"}])
        self.assertEqual(issues[0]["reason"], "音频与文稿不一致")

    def test_lightweight_consistency_catches_edited_script(self):
        """改了文稿只重排时间轴：轻量核对必须不让它过（否则旧音频配新字幕）。"""
        self._manifest([self._segment("s01", "原来的文案内容在这里。", 3.0)])
        issues = gate.consistency_defects(self.project, [{"id": "s01", "text": "改过的文案内容在这里。"}])
        self.assertEqual(issues[0]["reason"], "音频与文稿不一致")

    def test_lightweight_consistency_passes_clean_project(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 7.0)])
        self.assertEqual(gate.consistency_defects(self.project, [{"id": "s01", "text": text}]), [])

    def test_faster_speaking_setting_widens_the_limit(self):
        """用户把语速调快（rate=204 ≈ 1.2 倍）时，正常快读不能被误判吞字。"""
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"  # 28 字
        self._manifest([self._segment("s01", text, 4.6)])  # 6.1 字/秒
        issues = gate.narration_defects(self.project, [{"id": "s01", "text": text}])
        self.assertEqual(len(issues), 1, "默认语速下 6.1 字/秒应判吞字")
        workspace.save_project_settings(self.project_id, {"rate": 204})
        self.assertEqual(gate.narration_defects(self.project, [{"id": "s01", "text": text}]), [])


class TtsReportTests(GateCase):
    def test_report_flags_truncated_duration(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 2.5)])
        report = sleep_story.build_tts_report(self.project, [{"id": "s01", "text": text}])
        self.assertFalse(report[0]["ok"])
        self.assertGreater(report[0]["min_duration"], report[0]["duration"])

    def test_report_passes_complete_duration(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 7.0)])
        report = sleep_story.build_tts_report(self.project, [{"id": "s01", "text": text}])
        self.assertTrue(report[0]["ok"])


class QcGateCheckTests(GateCase):
    """成片闸口：QC 报告里必须带这两条，并且跟闸口同一套判据。"""

    def test_checks_cover_both_failure_classes(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 2.5)])
        segments = [{"id": "s01", "text": "今天咱们聊，东北王张作霖。"}]
        items = gate.checks(self.project, segments)
        labels = {item["label"]: item for item in items}
        self.assertFalse(labels["正文不复读报题"]["ok"])
        self.assertFalse(labels["旁白逐段完整"]["ok"])

    def test_clean_project_passes_both(self):
        text = "钉过马掌当过胡子大字不识几个的张作霖到底怎么一步步起来的"
        self._manifest([self._segment("s01", text, 7.0)])
        segments = [{"id": "s01", "text": text}]
        items = gate.checks(self.project, segments)
        self.assertTrue(all(item["ok"] for item in items), [item["detail"] for item in items])

    def test_missing_segments_file_is_reported(self):
        items = gate.checks(self.project, [])
        self.assertEqual(items[0]["id"], "gate_segments")
        self.assertFalse(items[0]["ok"])

    def test_qc_report_includes_gate_checks(self):
        """run_qc 的 14 项里必须已经包含门禁两项（不靠人工记得加）。"""
        import inspect

        source = inspect.getsource(sleep_story.run_qc)
        self.assertIn("gate.checks", source)
        self.assertIn("gate.checks", inspect.getsource(__import__("server.qc", fromlist=["qc"]).run_qc))


if __name__ == "__main__":
    unittest.main()
