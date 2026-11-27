#!/usr/bin/env python3
"""封面排版回归：文字到底部、最多两行、只放主题。

旧版把整串项目名（睡前历史人物志 东北王张作霖）刷在画面顶部，按像素硬切成三行，
正好压住主角的脸；而且「最多两行」的校验漏了在循环外补的最后一行，限两行也能出三行。
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from server import copywriter, sleep_story, workspace

SCRIPT = (
    "睡前历史人物志：二十六分钟带你看完东北王张作霖的一生\n"
    "钉过马掌、当过胡子，大字不识几个的张作霖，到底怎么一步步成为北洋的最高掌权人？\n"
)


class CoverTextTests(unittest.TestCase):
    def test_title_is_subject_only(self):
        """封面大字只放主题：栏目前缀、时长、「的一生」都不上封面。"""
        self.assertEqual(
            copywriter.cover_title(SCRIPT, "睡前历史人物志·东北王张作霖"),
            "东北王张作霖",
        )

    def test_title_falls_back_to_project_name(self):
        self.assertEqual(
            copywriter.cover_title("", "睡前历史人物志·东北王张作霖"),
            "东北王张作霖",
        )

    def test_hook_is_one_short_sentence(self):
        hook = copywriter.cover_hook(SCRIPT)
        self.assertTrue(hook)
        self.assertLessEqual(len(hook), 20)
        self.assertTrue(hook.endswith("？"))


class CoverLineBreakTests(unittest.TestCase):
    def test_never_more_than_two_lines(self):
        """限两行就必须真是两行——旧实现会吐出三行。"""
        for title in ("睡前历史人物志 东北王张作霖", "秦始皇陵的惊天秘密", "汉武帝和他的丞相们"):
            lines = sleep_story._split_cover_title(title)
            self.assertLessEqual(len(lines), 2, title)
            self.assertTrue(all(lines), title)

    def test_short_title_stays_on_one_line(self):
        self.assertEqual(sleep_story._split_cover_title("十大意难平人物"), ["十大意难平人物"])
        self.assertEqual(sleep_story._split_cover_title("东北王张作霖"), ["东北王张作霖"])

    def test_space_is_the_preferred_break(self):
        self.assertEqual(sleep_story._split_cover_title("明修栈道 暗度陈仓"), ["明修栈道", "暗度陈仓"])
        self.assertEqual(sleep_story._split_cover_title("传国玉玺 下落之谜"), ["传国玉玺", "下落之谜"])

    def test_lines_do_not_start_with_particle(self):
        for title in ("秦始皇陵的惊天秘密", "五代十国到底有多乱", "睡前历史人物志 东北王张作霖"):
            for line in sleep_story._split_cover_title(title)[1:]:
                self.assertNotIn(line[0], "的了", f"{title} → {line}")


class CoverPositionTests(unittest.TestCase):
    """真画一张出来量像素：金色大字必须落在下三分之一，不许压脸。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "output").mkdir()
        (self.root / "output" / "final.mp4").write_bytes(b"")
        art = self.root / "scenes" / "opening.png"
        art.parent.mkdir()
        Image.new("RGB", (960, 720), (18, 24, 40)).save(art)
        (self.root / "timeline.json").write_text(
            json.dumps({"duration": 480, "shots": [[0.0, 8.36, str(art)]]}), encoding="utf-8"
        )
        (self.root / "script.txt").write_text(SCRIPT, encoding="utf-8")
        self.project = {"id": "cov01", "name": "睡前历史人物志·东北王张作霖", "script": ""}

    def _build(self):
        with patch.object(workspace, "project_dir", lambda _pid: self.root):
            return sleep_story.build_publish(self.project, {"id": "sleep-story"}, {"hook": ""})

    def test_cover_sizes(self):
        """抖音要两张（竖 3:4 + 横 4:3），只出竖版时横版会被裁掉底部文字。"""
        self._build()
        for name, size in (
            ("cover_douyin.png", (1080, 1440)),
            ("cover_douyin_4x3.png", (1440, 1080)),
            ("cover_kuaishou.png", (960, 540)),
        ):
            with Image.open(self.root / "publish" / name) as image:
                self.assertEqual(image.size, size, name)

    def test_gold_text_sits_in_bottom_third(self):
        self._build()
        for name in ("cover_douyin.png", "cover_douyin_4x3.png", "cover_kuaishou.png"):
            image = np.asarray(Image.open(self.root / "publish" / name).convert("RGB")).astype(int)
            r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
            gold = (r > 200) & (g > 150) & (b < 180) & ((r - b) > 50)
            rows = np.where(gold.any(axis=1))[0]
            self.assertTrue(len(rows), f"{name} 没有画出金色大字")
            height = image.shape[0]
            self.assertGreater(rows.min() / height, 0.55, f"{name} 文字跑到上半张了")
            self.assertLess(rows.max() / height, 0.995, f"{name} 文字贴到最底边了")

    def test_cover_title_has_no_column_prefix(self):
        """画上去的字不含「睡前历史人物志」：那行品牌语已经在底部品牌行。"""
        self._build()
        metadata = json.loads((self.root / "publish" / "metadata.json").read_text(encoding="utf-8"))
        self.assertTrue(metadata["title"].startswith("睡前故事篇之"), "发布标题仍是完整选题")


if __name__ == "__main__":
    unittest.main()
