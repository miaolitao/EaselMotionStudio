#!/usr/bin/env python3
"""存储管理：分组统计、逐文件清理、项目真删除（逐文件删除防止假删复活）。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import store, workspace


class StorageTests(unittest.TestCase):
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
        store.create_project("stor-1", "存储项目", "sleep-story", "助眠故事", ["tts"])
        self.project = store.get_project("stor-1")
        self.root = workspace.ensure_project(self.project, [])

        # 造产物：output/final.mp4（最终产物）、render/frames（临时缓存）、audio/s01.wav（中间产物）
        output = self.root / "output"
        (output / "final.mp4").write_bytes(b"v" * 1000)
        frames = self.root / "render" / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        (frames / "f001.png").write_bytes(b"p" * 200)
        (frames / "f002.png").write_bytes(b"p" * 300)
        audio = self.root / "audio"
        audio.mkdir(parents=True, exist_ok=True)
        (audio / "s01.wav").write_bytes(b"a" * 400)
        (audio / "_gap.wav").write_bytes(b"g" * 50)
        (self.root / "render" / "rough.mp4").write_bytes(b"r" * 900)

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_storage_summary_groups(self):
        groups = {group["key"]: group for group in workspace.storage_summary("stor-1")}
        self.assertEqual(groups["output"]["category"], "final")
        self.assertEqual(groups["output"]["files"], 1)
        self.assertEqual(groups["output"]["bytes"], 1000)
        self.assertEqual(groups["render"]["category"], "intermediate")
        self.assertEqual(groups["render"]["files"], 1)  # 只剩 rough.mp4
        self.assertEqual(groups["frames"]["category"], "junk")  # 帧缓存归临时缓存
        self.assertEqual(groups["frames"]["files"], 2)
        self.assertEqual(groups["audio"]["files"], 1)  # _gap.wav 归临时缓存，不重复计
        self.assertTrue(groups["output"]["exists"])
        self.assertFalse(groups["scenes"]["exists"])

    def test_cleanup_storage_removes_files_keeps_dirs(self):
        result = workspace.cleanup_storage("stor-1", ["render"])
        self.assertEqual(result["cleaned"][0]["removed_files"], 1)
        self.assertEqual(result["cleaned"][0]["freed_bytes"], 900)
        self.assertFalse((self.root / "render" / "rough.mp4").exists())
        self.assertTrue((self.root / "render").is_dir())  # 目录骨架保留
        # 最终产物与帧缓存不受影响
        self.assertTrue((self.root / "output" / "final.mp4").is_file())
        self.assertTrue((self.root / "render" / "frames" / "f001.png").is_file())

    def test_junk_cleanup_frees_cache_without_touching_artifacts(self):
        result = workspace.cleanup_storage("stor-1", ["frames", "temp"])
        freed = sum(item["freed_bytes"] for item in result["cleaned"])
        self.assertEqual(freed, 500 + 50)  # 两帧 + _gap.wav
        self.assertFalse((self.root / "render" / "frames").exists())
        self.assertFalse((self.root / "audio" / "_gap.wav").exists())
        # 旁白与成片都还在
        self.assertTrue((self.root / "audio" / "s01.wav").is_file())
        self.assertTrue((self.root / "output" / "final.mp4").is_file())

    def test_storage_overview_separates_three_categories(self):
        data = workspace.storage_overview()
        categories = {item["key"]: item for item in data["categories"]}
        self.assertEqual(categories["final"]["bytes"], 1000)
        self.assertEqual(categories["intermediate"]["bytes"], 400 + 900)
        self.assertEqual(categories["junk"]["files"], 3)
        self.assertEqual(len(data["projects"]), 1)
        self.assertEqual(data["projects"][0]["id"], "stor-1")
        self.assertEqual(data["reclaimable_bytes"], 1850)  # 中间 1300 + 缓存 550

    def test_delete_tree_removes_nested_files(self):
        nested = self.root / "audio"
        (nested / "s01.wav").write_bytes(b"a")
        (nested / "sub").mkdir(exist_ok=True)
        (nested / "sub" / "s02.wav").write_bytes(b"b")
        removed = workspace.delete_tree(nested)
        self.assertGreaterEqual(removed, 2)
        self.assertFalse(nested.exists())

    def test_delete_tree_missing_path_is_noop(self):
        self.assertEqual(workspace.delete_tree(self.root / "no-such-dir"), 0)


class ProjectRealDeleteTests(unittest.TestCase):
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
        store.create_project("del-1", "待删项目", "sleep-story", "助眠故事", ["tts"])
        self.project = store.get_project("del-1")
        self.root = workspace.ensure_project(self.project, [{"id": "s01", "index": 1, "text": "夜色", "character_count": 2, "warning": None}])
        output = self.root / "output"
        if not output.exists():
            output.mkdir(parents=True)
        (output / "final.mp4").write_bytes(b"v")

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_files_deleted_then_db_row_gone(self):
        # 与 do_DELETE 的顺序一致：先删文件再删记录，杜绝「假删后重启复活」
        workspace.delete_project_files("del-1")
        self.assertFalse(self.root.exists())
        self.assertTrue(store.delete_project("del-1"))
        self.assertIsNone(store.get_project("del-1"))
        self.assertEqual(workspace.restore_projects_from_disk(), [])

    def test_restore_ignores_missing_dir(self):
        store.delete_project("del-1")
        workspace.delete_project_files("del-1")
        self.assertEqual(workspace.restore_projects_from_disk(), [])


if __name__ == "__main__":
    unittest.main()


class FrontendStorageMarkupTests(unittest.TestCase):
    """防回归：内联 onclick 里不能出现双引号，否则属性被截断、按钮点了没反应。"""

    def setUp(self):
        self.source = (Path(__file__).resolve().parents[1] / "app" / "app.js").read_text(encoding="utf-8")

    def test_onclick_has_no_double_quotes(self):
        import re

        broken = []
        for match in re.finditer(r'onclick="([^"]*)"', self.source):
            body = match.group(1)
            if "${" in body and '"' in body:
                broken.append(body[:80])
            if "JSON.stringify" in body:
                broken.append(body[:80])
        self.assertEqual(broken, [], f"内联 onclick 参数里有双引号，会被属性截断：{broken}")

    def test_cleanup_buttons_use_single_quoted_keys(self):
        self.assertIn("function jsKeyList(", self.source)
        self.assertNotIn("${JSON.stringify(junkKeys)}", self.source)
        self.assertNotIn("${JSON.stringify(intermediateKeys)}", self.source)

    def test_project_cards_two_per_row(self):
        """项目卡片一行 2 个：项目面板必须包在 storage-projects 网格里。"""
        self.assertIn('<div class="storage-projects">', self.source)
        css = (Path(__file__).resolve().parents[1] / "app" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".storage-projects {", css)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", css)


class StorageRootSettingsTests(unittest.TestCase):
    """产物根目录可改（设置页）：默认路径、自定义路径、迁移、拒绝危险路径。"""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        projects = root / "data" / "projects"
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", projects),
            # 自定义根目录功能只在「默认根 = PROJECTS_DIR」时才读设置，
            # 两个常量一起改，测试才走真实的设置读取分支。
            patch.object(workspace, "DEFAULT_PROJECTS_DIR", projects),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        workspace._clear_root_cache()
        store.init_db()
        store.create_project("root-1", "路径项目", "sleep-story", "助眠故事", ["tts"])
        self.project = store.get_project("root-1")
        self.root = workspace.ensure_project(self.project, [])
        (self.root / "output" / "final.mp4").write_bytes(b"v" * 1024)
        self.temp = root

    def tearDown(self):
        workspace._clear_root_cache()
        self.addCleanup(self.tempdir.cleanup)

    def test_default_settings(self):
        data = workspace.storage_settings()
        self.assertFalse(data["customized"])
        self.assertEqual(Path(data["root"]), self.temp / "data" / "projects")
        self.assertEqual(data["default_root"], str(workspace.DEFAULT_PROJECTS_DIR))
        self.assertEqual(data["projects"], 1)

    def test_custom_root_takes_effect(self):
        target = self.temp / "外置盘" / "ease-artifacts"
        data = workspace.set_projects_root(str(target), migrate=False)
        self.assertTrue(data["customized"])
        self.assertEqual(Path(data["root"]).resolve(), target.resolve())
        # 老项目还在默认目录里，照样能找到（不会变成空目录）
        self.assertEqual(workspace.project_dir("root-1"), self.root)
        # 新项目直接落到新根目录
        self.assertEqual(workspace.project_dir("brand-new").resolve(), target.resolve() / "brand-new")
        # 新建项目会真的建在新目录下
        store.create_project("root-2", "新项目", "sleep-story", "助眠故事", ["tts"])
        created = workspace.ensure_project(store.get_project("root-2"), [])
        self.assertEqual(created.parent, target.resolve())

    def test_migrate_moves_existing_project(self):
        target = self.temp / "moved"
        data = workspace.set_projects_root(str(target), migrate=True)
        self.assertEqual([item["id"] for item in data["moved"]], ["root-1"])
        self.assertTrue((target / "root-1" / "output" / "final.mp4").is_file())
        self.assertFalse(self.root.exists())
        self.assertEqual(workspace.project_dir("root-1").resolve(), target.resolve() / "root-1")
        # 迁移后存储统计照样能读到成片
        groups = {group["key"]: group for group in workspace.storage_summary("root-1")}
        self.assertEqual(groups["output"]["bytes"], 1024)

    def test_second_save_can_move_legacy_projects_later(self):
        """先换路径不搬，之后再保存一次（路径不变）也能把老项目补搬过去。"""
        target = self.temp / "moved-later"
        workspace.set_projects_root(str(target), migrate=False)
        self.assertEqual(workspace.project_dir("root-1"), self.root)  # 还在老目录
        self.assertEqual(len(workspace.storage_settings()["legacy_projects"]), 1)
        data = workspace.set_projects_root(str(target), migrate=True)
        self.assertEqual([item["id"] for item in data["moved"]], ["root-1"])
        self.assertTrue((target / "root-1" / "output" / "final.mp4").is_file())
        self.assertEqual(workspace.storage_settings()["legacy_projects"], [])
        # 已经在目标位置的项目再迁移一次是空操作，不算失败
        again = workspace.set_projects_root(str(target), migrate=True)
        self.assertEqual(again["moved"], [])
        self.assertEqual(again["failed"], [])

    def test_reject_path_inside_project(self):
        with self.assertRaises(workspace.StorageError):
            workspace.set_projects_root(str(self.root / "output"))
        with self.assertRaises(workspace.StorageError):
            workspace.set_projects_root(str(self.root))

    def test_reject_file_path(self):
        file = self.temp / "not-a-dir.txt"
        file.write_text("x", encoding="utf-8")
        with self.assertRaises(workspace.StorageError):
            workspace.set_projects_root(str(file))

    def test_empty_root_resets_to_default(self):
        workspace.set_projects_root(str(self.temp / "somewhere"))
        data = workspace.set_projects_root("")
        self.assertFalse(data["customized"])
        self.assertEqual(workspace.projects_root(), workspace.DEFAULT_PROJECTS_DIR)

    def test_group_target_points_at_group_dir(self):
        self.assertEqual(workspace.group_target("root-1", "output"), self.root / "output")
        self.assertEqual(workspace.group_target("root-1", "project"), self.root)
        self.assertIsNone(workspace.group_target("root-1", "no-such-group"))

    def test_reveal_missing_path_raises(self):
        from server import reveal

        with self.assertRaises(reveal.RevealError):
            reveal.reveal(self.root / "no-such-dir")


class StorageApiTests(unittest.TestCase):
    """/api/storage/settings 与 /api/storage/reveal 的参数校验（不起服务器，直接调存储层）。"""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        projects = root / "data" / "projects"
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", projects),
            # 自定义根目录功能只在「默认根 = PROJECTS_DIR」时才读设置，
            # 两个常量一起改，测试才走真实的设置读取分支。
            patch.object(workspace, "DEFAULT_PROJECTS_DIR", projects),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        workspace._clear_root_cache()
        store.init_db()
        self.temp = root

    def tearDown(self):
        workspace._clear_root_cache()
        self.addCleanup(self.tempdir.cleanup)

    def test_unknown_project_group_returns_none(self):
        self.assertIsNone(workspace.group_target("missing-project", "output"))

    def test_root_is_created_on_save(self):
        target = self.temp / "deep" / "nested" / "artifacts"
        data = workspace.set_projects_root(str(target))
        self.assertTrue(target.is_dir())
        self.assertTrue(data["writable"])
