#!/usr/bin/env python3
"""发布文案规则：标题句式、50 字上限、5 个标签、简介品牌行，以及不允许项目名顶替标题。"""

import unittest
import unittest.mock
from pathlib import Path

from server import copywriter
from server.main import normalize_publish_metadata

ROOT = Path(__file__).resolve().parents[1]

ZHANG_SCRIPT = """睡前历史人物志：二十六分钟带你看完东北王张作霖的一生

钉过马掌、当过胡子，大字不识几个的张作霖，到底怎么一步步成为北洋的最高掌权人？

夜色沉下来，我们把灯调暗一点。今晚不讲宫廷里的风花雪月，讲一个从马棚里走出来的东北王。
"""


class TitleRuleTest(unittest.TestCase):
    def test_zhang_title_follows_sleep_rule(self):
        copy = copywriter.sleep_copy(
            {"name": "睡前历史人物志·东北王张作霖"},
            {"duration": 505.971},
            ZHANG_SCRIPT,
        )
        title = copy["title"]
        self.assertTrue(title.startswith("睡前故事篇之8分钟"))
        self.assertIn("东北王张作霖", title)
        self.assertLessEqual(len(title), copywriter.TITLE_LIMIT)
        self.assertIn("？", title)
        self.assertNotEqual(title, "睡前历史人物志·东北王张作霖")

    def test_minutes_come_from_real_duration(self):
        copy = copywriter.sleep_copy({"name": "苏东坡"}, {"duration": 16 * 60 + 20}, ZHANG_SCRIPT)
        self.assertTrue(copy["title"].startswith("睡前故事篇之16分钟"))

    def test_long_hook_is_trimmed_to_limit(self):
        script = "睡前故事篇：带你了解一个很长很长的主题\n" + "，".join(["这是一段很长的铺垫描述"] * 6) + "？"
        title = copywriter.sleep_copy({"name": "长标题"}, {"duration": 600}, script)["title"]
        self.assertLessEqual(len(title), copywriter.TITLE_LIMIT)

    def test_markdown_header_is_not_used_as_subject(self):
        script = "# 晚风讲史 · 睡前栏目 第五期，到底谁最强》口播文稿 v1（待审核）\n\n今晚聊三国。\n"
        copy = copywriter.sleep_copy({"name": "三国谋士"}, {"duration": 600}, script)
        self.assertNotIn("#", copy["title"])
        self.assertNotIn("口播文稿", copy["title"])
        self.assertIn("三国谋士", copy["title"])

    def test_without_script_subject_falls_back_to_project_name(self):
        copy = copywriter.sleep_copy({"name": "睡前历史人物志·武则天"}, {"duration": 600}, "")
        self.assertIn("武则天", copy["title"])


class TagRuleTest(unittest.TestCase):
    def test_five_tags_with_mandatory_pair(self):
        tags = copywriter.tags_for(ZHANG_SCRIPT, "睡前历史人物志·东北王张作霖")
        self.assertEqual(len(tags), 5)
        self.assertEqual(tags[:2], ["睡前故事", "助眠"])

    def test_subject_and_era_tags_are_derived(self):
        tags = copywriter.tags_for(ZHANG_SCRIPT, "睡前历史人物志·东北王张作霖")
        self.assertIn("张作霖", tags)
        self.assertIn("民国", tags)
        self.assertIn("历史人物", tags)

    def test_title_prefix_is_stripped_for_subject_tag(self):
        self.assertEqual(copywriter._subject_tag("东北王张作霖的一生", "x"), "张作霖")


class DescriptionRuleTest(unittest.TestCase):
    def test_description_has_hook_and_brand_line(self):
        copy = copywriter.sleep_copy({"name": "睡前历史人物志·东北王张作霖"}, {"duration": 505.971}, ZHANG_SCRIPT)
        self.assertIn("大字不识几个", copy["description"])
        self.assertTrue(copy["description"].endswith(copywriter.BRAND_LINE))

    def test_description_never_falls_back_to_project_name_only(self):
        copy = copywriter.sleep_copy({"name": "测试项目"}, {"duration": 600}, ZHANG_SCRIPT)
        self.assertNotEqual(copy["description"].strip(), "测试项目")


class PipelineWiringTest(unittest.TestCase):
    """标题必须来自规则，不能被「项目名」覆盖。"""

    def test_pipeline_does_not_force_project_name_as_title(self):
        source = (ROOT / "server" / "pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn('sleep_story.build_pack(project, template, {"title": project["name"]})', source)

    def test_publish_route_dispatches_sleep_story_pack(self):
        source = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
        self.assertIn("sleep_story.build_pack(project, template, metadata)", source)

    def test_normalize_metadata_uses_rule_when_body_is_empty(self):
        project = {"id": "x", "name": "睡前历史人物志·东北王张作霖", "template_id": "sleep-story"}
        template = {"id": "sleep-story", "name": "睡前故事"}
        with unittest.mock.patch.object(copywriter, "for_project", lambda _project: copywriter.sleep_copy(project, {"duration": 505.971}, ZHANG_SCRIPT)):
            metadata = normalize_publish_metadata(project, template, {})
        self.assertTrue(metadata["title"].startswith("睡前故事篇之8分钟"))
        self.assertEqual(len(metadata["tags"]), 5)

    def test_normalize_metadata_keeps_manual_edits(self):
        project = {"id": "x", "name": "睡前历史人物志·东北王张作霖", "template_id": "sleep-story"}
        template = {"id": "sleep-story", "name": "睡前故事"}
        metadata = normalize_publish_metadata(project, template, {"title": "我自己改的标题", "tags": "a,b"})
        self.assertEqual(metadata["title"], "我自己改的标题")
        self.assertEqual(metadata["tags"], ["a", "b"])


if __name__ == "__main__":
    unittest.main()


class PlatformTitleFitTest(unittest.TestCase):
    """平台标题上限：抖音 30 字硬校验，超一个字整单失败（实测 41/30）。"""

    def test_douyin_title_is_cut_at_punctuation(self):
        from server.publish_jobs import fit_title

        long = "睡前故事篇之8分钟带你看完东北王张作霖的一生，到底怎么一步步成为北洋的最高掌权人？"
        out = fit_title(long, "douyin")
        self.assertLessEqual(len(out), 30)
        self.assertEqual(out, "睡前故事篇之8分钟带你看完东北王张作霖的一生", "应停在逗号处，保住主干")

    def test_platform_without_limit_keeps_full_title(self):
        from server.publish_jobs import fit_title

        long = "睡前故事篇之8分钟带你看完东北王张作霖的一生，到底怎么一步步成为北洋的最高掌权人？"
        self.assertEqual(fit_title(long, "kuaishou"), long)

    def test_xiaohongshu_stays_within_twenty(self):
        from server.publish_jobs import fit_title

        long = "睡前故事篇之8分钟带你看完东北王张作霖的一生，到底怎么一步步成为北洋的最高掌权人？"
        out = fit_title(long, "xiaohongshu")
        self.assertLessEqual(len(out), 20)
        self.assertTrue(out.startswith("睡前故事篇之"))

    def test_title_without_punctuation_is_ellipsized(self):
        from server.publish_jobs import fit_title

        out = fit_title("一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十多出来的字", "douyin")
        self.assertLessEqual(len(out), 30)
        self.assertTrue(out.endswith("…"))
