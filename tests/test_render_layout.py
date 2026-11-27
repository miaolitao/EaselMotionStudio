#!/usr/bin/env python3
"""片头/正片版式锁：对齐原版晚风讲史 render_player_ui 的视觉标准。

这套断言是为了防止以后改代码时悄悄回退——标题缩小、红笔刷/耳机提示/角标/
播放器控件/字幕线星/频谱任一丢失，都会在这里失败。
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # Pillow 是可选的渲染依赖；缺它时只跳过版式测试
    Image = None

from server import sleep_story


def _make_timeline(root: Path) -> dict:
    """造一个最小 timeline：两张图、一句字幕、6 秒时长。"""
    images = []
    for index in range(2):
        path = root / f"shot{index}.png"
        image = Image.new("RGB", (960, 720), (30 + index * 40, 40, 60))
        image.save(path)
        images.append([0.0, 3.0, str(path), "场景", False][:3] + [False])
    timeline = {
        "width": 960,
        "height": 720,
        "fps": 24,
        "duration": 6.0,
        "show_title": "三十六计·明修栈道暗度陈仓",
        "intro_topic": "三十六计之明修栈道，暗度陈仓",
        "shots": [[0.0, 3.0, images[0][2], "场景", False], [3.0, 6.0, images[1][2], "场景", False]],
        "cues": [[2.0, 5.0, "要看得见的一条路"]],
        "segments": [],
    }
    return timeline


@unittest.skipUnless(Image is not None, "需要 Pillow 才能渲染版式测试")
class RenderLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.timeline = _make_timeline(self.root)
        self.project = {"id": "layout-test", "name": "版式测试"}
        self.ctx, self.total = sleep_story._build_render_context(self.project, self.timeline)

    def tearDown(self):
        self.tempdir.cleanup()

    def _frame(self, seconds: float) -> Image.Image:
        index = int(round(seconds * self.ctx["fps"]))
        raw = sleep_story._compose_frame(index, self.ctx)
        return Image.frombytes("RGB", (960, 720), raw)

    def test_title_keeps_large_brush_scale(self):
        # 长标题也不能缩成小字：保持 72px 以内的大字号，最多三行
        self.assertGreaterEqual(self.ctx["title_font_size"], 64)
        self.assertLessEqual(len(self.ctx["title_lines"]), 3)
        self.assertEqual("".join(self.ctx["title_lines"]).replace(" ", ""),
                         "三十六计明修栈道暗度陈仓")

    def test_title_splits_on_semantic_breaks(self):
        self.assertEqual(self.ctx["title_lines"], ["三十六计", "明修栈道", "暗度陈仓"])

    def test_red_brush_drawn_below_title(self):
        frame = self._frame(5.0)
        y = int(self.ctx["title_brush_y"])
        # 深红笔刷叠在压暗后的底图上，R 约 100-130、G/B 都低于 60
        samples = [frame.getpixel((x, y + 4)) for x in range(600, 900, 12)]
        reds = [p for p in samples if p[0] > 90 and p[1] < 60 and p[2] < 60]
        self.assertGreater(len(reds), 3, "标题下方应有红笔刷")

    def test_corner_disclaimer_present(self):
        frame = self._frame(5.0)
        band = [frame.getpixel((x, 20)) for x in range(700, 950, 4)]
        bright = [p for p in band if min(p) > 180]
        self.assertGreater(len(bright), 2, "右上角应有「历史科普 无不良引导」")

    def test_player_controls_present(self):
        frame = self._frame(5.0)
        y = 690
        band = [frame.getpixel((x, y)) for x in range(140, 860, 2)]
        bright = [p for p in band if min(p) > 200]
        self.assertGreater(len(bright), 20, "底部应有播放器控制图标")

    def test_subtitle_has_line_and_text(self):
        frame = self._frame(3.0)
        # 上线 y=486、下线 y=578：应有连续浅色线
        top = [frame.getpixel((x, 486)) for x in range(200, 760, 6)]
        self.assertGreater(len([p for p in top if min(p) > 150]), 40, "字幕上方应有装饰线")
        # 文字区域应有亮像素
        text = [frame.getpixel((x, 530)) for x in range(300, 660, 3)]
        self.assertGreater(len([p for p in text if min(p) > 180]), 5, "字幕应有文字")

    def test_spectrum_uses_audio_envelope(self):
        self.assertEqual(len(self.ctx["flicker"]), 240)
        self.assertEqual(len(self.ctx["flicker"][0]), 180)
        self.assertEqual(len(self.ctx["envelope"]), self.total)

    def test_intro_fullscreen_uses_topic_title(self):
        frame = self._frame(0.5)
        # 片头是「今天咱们聊」+ 主题：画面中央偏上应有大量亮字像素
        band = [frame.getpixel((x, 290)) for x in range(260, 700, 4)]
        self.assertGreater(len([p for p in band if min(p) > 150]), 8, "片头应有「今天咱们聊」大字")


if __name__ == "__main__":
    unittest.main()
