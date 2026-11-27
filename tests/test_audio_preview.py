"""preview_voice：音色试听只走指定引擎，不静默回退。"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server import audio


def fake_config(engine: str, voice: str = "") -> dict:
    return {"providers": {"tts": {"active": engine, engine: {"type": "x", "voice": voice}}}}


class PreviewVoiceTests(unittest.TestCase):
    def test_unknown_engine_rejected(self):
        with self.assertRaises(audio.AudioError):
            audio.preview_voice("agnes_image", fake_config("system_tts"))

    def test_engine_map_covers_voice_sources(self):
        self.assertEqual(
            set(audio.PREVIEW_ENGINES),
            {"system_tts", "local_cosyvoice3", "edge_tts", "cloud_tts"},
        )

    def test_routes_to_requested_engine_only(self):
        called = []
        with mock.patch.object(audio, "_probe_duration", return_value=1.5), \
             mock.patch.object(audio, "_system_tts", side_effect=lambda *a, **k: called.append("system")):
            audio.preview_voice("system_tts", fake_config("system_tts"), voice="Tingting")
        with mock.patch.object(audio, "_probe_duration", return_value=1.5), \
             mock.patch.object(audio, "_edge_tts", side_effect=lambda *a, **k: called.append("edge")):
            audio.preview_voice("edge_tts", fake_config("edge_tts"), voice="zh-CN-XiaoxiaoNeural")
        self.assertEqual(called, ["system", "edge"])

    def test_voice_and_rate_overlay_into_engine_config(self):
        captured = {}
        def fake_system(segments, config, audio_dir, log, gap=0.0):
            captured["config"] = config
            (audio_dir / "preview.wav").write_bytes(b"RIFF")
        with mock.patch.object(audio, "_probe_duration", return_value=1.5), \
             mock.patch.object(audio, "_system_tts", side_effect=fake_system):
            result = audio.preview_voice("system_tts", fake_config("system_tts"), voice="Tingting", rate="200")
        self.assertEqual(captured["config"].get("voice"), "Tingting")
        self.assertEqual(captured["config"].get("rate"), 200)
        self.assertEqual(result["provider"], "system_tts")

    def test_missing_audio_raises(self):
        with mock.patch.object(audio, "ROOT", Path(tempfile.mkdtemp())), \
             mock.patch.object(audio, "_system_tts", side_effect=lambda *a, **k: None):
            with self.assertRaises(audio.AudioError):
                audio.preview_voice("system_tts", fake_config("system_tts"))

    def test_invalid_system_voice_rejected_before_synth(self):
        with mock.patch.object(audio, "ROOT", Path(tempfile.mkdtemp())), \
             mock.patch.object(audio, "check_system_voice", return_value=(False, "音色不在清单里"), create=True), \
             mock.patch.object(audio, "_system_tts", side_effect=self._fail_if_called):
            with self.assertRaises(audio.AudioError):
                audio.preview_voice("system_tts", fake_config("system_tts"), voice="NoSuchVoice")

    @staticmethod
    def _fail_if_called(*args, **kwargs):
        raise AssertionError("音色校验失败后不应进入合成")

    def test_default_sample_text_is_short(self):
        import re
        han = len(re.findall(r"[\u4e00-\u9fff]", audio.PREVIEW_TEXT))
        self.assertLess(han, 40)


def _write_wav(path: Path, rate: int, samples: list[int]) -> None:
    import array
    import wave
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        buffer = array.array("h", samples)
        writer.writeframes(buffer.tobytes())


class TrimTailNoiseTests(unittest.TestCase):
    RATE = 48000

    def _synth(self, tmp: Path, pattern: str) -> tuple[Path, int]:
        """pattern: s=语音（440Hz 正弦） q=静默 n=高频啸叫（ZCR≈8000），各 100ms。"""
        import math
        rate = self.RATE
        samples = []
        for ch in pattern:
            n = int(0.1 * rate)
            if ch == "n":
                samples.extend(20000 if (i // 3) % 2 == 0 else -20000 for i in range(n))
            elif ch == "s":
                samples.extend(int(20000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n))
            else:
                samples.extend([0] * n)
        path = tmp / "seg.wav"
        _write_wav(path, rate, samples)
        return path, len(samples)

    def test_cuts_garbage_after_quiet_gap(self):
        """语音 → 静默间隙 → 高频残留：残留要被剪掉，语音保留。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, total = self._synth(Path(tmp), "s" * 8 + "qss" + "qq" + "nnnn")
            before = _read_wav(path)
            audio._trim_tail_noise(path)
            after = _read_wav(path)
            self.assertLess(len(after), total * 0.9)            # 剪掉了一段
            self.assertGreater(len(after), total * 0.5)        # 没有误剪一半以上
            self.assertEqual(len(before), total)               # 原文件没被误改
            tail = after[-int(0.05 * self.RATE):]
            peak = max(abs(s) for s in tail)
            self.assertLess(peak, 20000 * 0.35)                # 尾部是渐隐后的静默

    def test_normal_speech_with_quiet_tail_untouched(self):
        """正常语音收尾（渐弱 + 静默）不剪：尾静默由上游 silenceremove 处理。

        旧实现会在这里把「最后一个低零交叉窗口」之后的语音当成残留，实测把
        s04 从 5.86s 剪到 3.15s、s02 从 8.86s 剪到 6.08s，听感是话没说完。
        """
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, total = self._synth(Path(tmp), "s" * 15 + "q" * 10)
            audio._trim_tail_noise(path)
            self.assertEqual(len(_read_wav(path)), total)

    def test_all_loud_audio_untouched(self):
        """全程都有声（找不到静默边界）：保守不剪。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, total = self._synth(Path(tmp), "s" * 20)
            audio._trim_tail_noise(path)
            self.assertEqual(len(_read_wav(path)), total)

    def test_short_audio_untouched(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, _ = self._synth(Path(tmp), "sq")
            audio._trim_tail_noise(path)
            self.assertEqual(len(_read_wav(path)), int(0.2 * self.RATE))

    def test_voice_like_tail_not_cut(self):
        """高频判据：静默后的低频响段是语音型残留，剪波形容易误伤，交给重录。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, total = self._synth(Path(tmp), "ssssqssqq" + "m" * 4)
            # m 用低频正弦替换（ZCR≈440），不满足高频判据
            import math
            rate = self.RATE
            samples = []
            voice = [int(20000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(0.1 * rate))]
            for ch in "ssssqssqq":
                if ch == "s":
                    samples.extend(voice)
                else:
                    samples.extend([0] * int(0.1 * rate))
            low_tail = [int(20000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(0.4 * rate))]
            samples.extend(low_tail)
            _write_wav(path, rate, samples)
            audio._trim_tail_noise(path)
            self.assertEqual(len(_read_wav(path)), len(samples))


def _read_wav(path: Path) -> list[int]:
    import array
    import wave
    with wave.open(str(path), "rb") as reader:
        return array.array("h", reader.readframes(reader.getnframes())).tolist()


class TrimTailNoiseTests2(unittest.TestCase):
    """真实场景回归：温情读书音色的残留是高频啸叫（零交叉率约 3.1-3.6k），
    且语音与残留之间的间隙只有约 0.12s，静默边界法找不到，必须靠零交叉率判据。"""

    RATE = 48000

    def _write(self, tmp: Path, chunks: list[tuple[str, float]]) -> tuple[Path, int]:
        """chunks: ("voice"|"quiet"|"hiss", seconds)。voice=440Hz 正弦（ZCR≈440），
        hiss=每 3 个样本翻转发号（ZCR≈8000，模拟高频残留）。"""
        import math
        rate = self.RATE
        samples = []
        for kind, seconds in chunks:
            n = int(seconds * rate)
            if kind == "voice":
                samples.extend(int(20000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n))
            elif kind == "hiss":
                samples.extend(20000 if (i // 3) % 2 == 0 else -20000 for i in range(n))
            else:
                samples.extend([0] * n)
        path = tmp / "seg.wav"
        _write_wav(path, rate, samples)
        return path, len(samples)

    def test_cuts_highfreq_garbage_after_short_gap(self):
        """语音 → 0.12s 短间隙 → 1s 高频残留（响到结尾）：残留要被剪掉。

        normalize 的 silenceremove 已把尾部静默删掉，进到裁剪器时残留通常
        就在文件末尾；这里按同样的形态构造。
        """
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path, total = self._write(Path(tmp), [
                ("voice", 1.5), ("quiet", 0.12), ("hiss", 1.0),
            ])
            audio._trim_tail_noise(path)
            after = _read_wav(path)
            self.assertLess(len(after), total * 0.68)          # 残留被剪掉
            self.assertGreater(len(after), total * 0.55)       # 语音主体保留
            tail_peak = max(abs(s) for s in after[-int(0.05 * self.RATE):])
            self.assertLess(tail_peak, 10000)

    def test_fricative_inside_speech_untouched(self):
        """语音中段的高频响段（擦音 s）不是尾部残留，整段音频不该被动。"""
        import math, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rate = self.RATE
            samples = []
            for _ in range(2):  # 两段语音，中间夹 0.15s 高频擦音
                samples.extend(int(20000 * math.sin(2 * math.pi * 440 * i / rate))
                               for i in range(int(0.6 * rate)))
                samples.extend([20000 if (i // 3) % 2 == 0 else -20000
                                for i in range(int(0.15 * rate))])
            samples.extend(int(20000 * math.sin(2 * math.pi * 440 * i / rate))
                           for i in range(int(0.4 * rate)))
            samples.extend([0] * int(0.3 * rate))
            path = Path(tmp) / "seg.wav"
            _write_wav(path, rate, samples)
            total = len(samples)
            audio._trim_tail_noise(path)
            self.assertEqual(len(_read_wav(path)), total)      # 擦音和尾静默都不动


class OrphanTailTests(unittest.TestCase):
    """孤立尾段检测：长静默后响到结尾 = CosyVoice 随机残留的特征。"""

    RATE = 48000

    def _build(self, tmp: Path, chunks: list[tuple[str, float]]) -> Path:
        import math
        rate = self.RATE
        samples = []
        for kind, seconds in chunks:
            n = int(seconds * rate)
            if kind == "voice":
                samples.extend(int(20000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n))
            elif kind == "loud":
                samples.extend([20000] * n)
            else:
                samples.extend([0] * n)
        path = tmp / "seg.wav"
        _write_wav(path, rate, samples)
        return path

    def test_long_quiet_then_loud_to_end_detected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(Path(tmp), [("voice", 1.0), ("quiet", 1.2), ("loud", 0.8), ("quiet", 0.1)])
            self.assertTrue(audio._has_orphan_tail(path, min_gap_s=0.5))

    def test_normal_speech_ending_not_detected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(Path(tmp), [("voice", 2.0), ("quiet", 0.15)])
            self.assertFalse(audio._has_orphan_tail(path, min_gap_s=0.5))

    def test_short_gap_not_detected(self):
        """残留前的静默不足 min_gap_s 时不算孤立尾段（这类由裁剪器处理）。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(Path(tmp), [("voice", 1.5), ("quiet", 0.12), ("loud", 1.0), ("quiet", 0.1)])
            self.assertFalse(audio._has_orphan_tail(path, min_gap_s=0.5))
            self.assertTrue(audio._has_orphan_tail(path, min_gap_s=0.1))


class TailTrimScopeTests(unittest.TestCase):
    """尾部残留裁剪只属于 CosyVoice；系统语音被误剪会让 TTS 时长 QC 失败。"""

    def test_default_normalize_does_not_trim(self):
        import inspect
        sig = inspect.signature(audio._normalize_wav)
        self.assertEqual(sig.parameters["trim_tail"].default, False)

    def test_cosyvoice_download_enables_trim(self):
        source = (Path(__file__).resolve().parents[1] / "server" / "audio.py").read_text(encoding="utf-8")
        self.assertIn("_normalize_wav(raw, attempt_path, trim_tail=True)", source)
        self.assertIn("if trim_tail:", source)

    def test_keep_ratio_blocks_over_trim(self):
        """剪到不足原长一半视为误判：短句 17 字曾被裁到 34%。"""
        self.assertGreaterEqual(audio._TAIL_MIN_KEEP_RATIO, 0.5)
        self.assertLess(audio._TAIL_MIN_KEEP_RATIO, 0.6)

    def test_system_tts_short_segment_survives(self):
        """模拟 say 出来的短句：高频尾音不能被当成残留剪掉。"""
        import math, struct, wave
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "raw.wav"
            dst = Path(tmp) / "out.wav"
            rate = 48000
            with wave.open(str(src), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
                samples = []
                for i in range(int(rate * 3.0)):
                    t = i / rate
                    # 前 2 秒低频「人声」，后 1 秒高频擦音收尾（模拟 Tingting 的尾音）
                    freq = 200 if t < 2.0 else 3200
                    amp = 8000 if t < 2.9 else max(0, int(8000 * (3.0 - t) / 0.1))
                    samples.append(int(amp * math.sin(2 * math.pi * freq * t)))
                w.writeframes(b"".join(struct.pack("<h", x) for x in samples))
            real_run = audio._run
            real_ffmpeg = audio._ffmpeg
            def local_run(cmd, **kwargs):
                # 把 ffmpeg 的输出目标从临时目录的 dst 保持原样，真跑一遍
                return real_run(cmd, **kwargs)
            with mock.patch.object(audio, "_trim_tail_noise", side_effect=AssertionError("系统语音不该裁剪")):
                audio._normalize_wav(src, dst)
            with wave.open(str(dst)) as w:
                kept = w.getnframes() / w.getframerate()
            self.assertGreater(kept, 2.7, f"3 秒的短句被裁到 {kept:.2f}s，会触发 TTS QC")


class SpeechRateGuardTests(unittest.TestCase):
    """吞字哨兵：CosyVoice 偶发「同一句话这次 6s、下次 8.9s」，靠语速兜住。"""

    RATE = 48000
    TEXT = "一二三四五六七八九十一二三四五六七八九十"  # 20 字，方便算语速

    def _tone(self, tmp: Path, seconds: float) -> Path:
        import math
        rate = self.RATE
        samples = [
            int(12000 * math.sin(2 * math.pi * 220 * i / rate))
            for i in range(int(seconds * rate))
        ]
        path = tmp / f"tone_{int(seconds * 100)}.wav"
        _write_wav(path, rate, samples)
        return path

    def test_punctuation_not_counted(self):
        self.assertEqual(audio.speech_chars("钉过马掌、当过胡子，大字不识几个的张作霖。"), 18)
        self.assertEqual(audio.speech_chars("  hi， 你好！ "), 4)

    def test_normal_rate_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._tone(Path(tmp), 4.5)          # 20 字 / 4.5s ≈ 4.4 字/秒
            self.assertIsNone(audio._segment_defect(path, self.TEXT))

    def test_truncated_audio_flagged(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._tone(Path(tmp), 2.0)          # 20 字 / 2.0s = 10 字/秒
            defect = audio._segment_defect(path, self.TEXT)
            self.assertIsNotNone(defect)
            self.assertIn("吞字", defect)

    def test_short_text_not_judged(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._tone(Path(tmp), 0.5)
            self.assertIsNone(audio._segment_defect(path, "他叫张作霖。"))

    def test_speed_setting_widens_limit(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._tone(Path(tmp), 2.4)          # 8.3 字/秒
            self.assertIsNotNone(audio._segment_defect(path, self.TEXT))
            # 用户把语速调到 1.6 倍时，同样的语速属于正常
            self.assertIsNone(audio._segment_defect(path, self.TEXT, audio._CPS_LIMIT * 1.6))

    def test_orphan_tail_reported_first(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rate = self.RATE
            samples = [int(12000 * (1 if i % 2 == 0 else -1)) for i in range(int(1.0 * rate))]
            samples += [0] * int(1.0 * rate)
            samples += [20000 if (i // 3) % 2 == 0 else -20000 for i in range(int(0.8 * rate))]
            path = Path(tmp) / "orphan.wav"
            _write_wav(path, rate, samples)
            self.assertIn("残留", audio._segment_defect(path, self.TEXT))


if __name__ == "__main__":
    unittest.main()
