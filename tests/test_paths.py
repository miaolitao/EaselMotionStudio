#!/usr/bin/env python3
"""数据根目录：打包态落到用户可见目录（macOS 下载 / Windows C 盘），旧目录自动迁移。"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import paths


class UserRootTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.home = Path(self.tempdir.name) / "home"
        self.home.mkdir()
        self.addCleanup(self._reload)  # 每个用例结束恢复真实求值

    def _reload(self):
        importlib.reload(paths)

    def _frozen(self, platform):
        # patch sys 模块属性（reload 后依然生效）；paths._is_frozen 读的就是它们
        return [patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", platform),
                patch.object(Path, "home", return_value=self.home)]

    def test_frozen_mac_uses_downloads(self):
        """打包态 macOS：数据根在下载目录，覆盖安装不动它。"""
        for patcher in self._frozen("darwin"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        self.assertEqual(paths.USER_ROOT, self.home / "Downloads" / "EaselMotionStudio")

    def test_legacy_root_migrates_whole(self):
        """升级后首次启动：旧 Application Support 数据整体搬进新根，数据库/登录态不丢。"""
        legacy = self.home / "Library" / "Application Support" / "EaselMotionStudio"
        (legacy / "data" / "projects").mkdir(parents=True)
        (legacy / "data" / "studio.db").write_text("db", encoding="utf-8")
        (legacy / ".env").write_text("KEY=1", encoding="utf-8")
        for patcher in self._frozen("darwin"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        root = paths.USER_ROOT
        self.assertEqual((root / "data" / "studio.db").read_text(encoding="utf-8"), "db")
        self.assertEqual((root / ".env").read_text(encoding="utf-8"), "KEY=1")
        self.assertFalse((legacy / "data").exists(), "旧目录应已搬空")

    def test_migration_is_idempotent(self):
        """二次启动/重复调用不重复迁移，也不报错。"""
        legacy = self.home / "Library" / "Application Support" / "EaselMotionStudio"
        (legacy / "data").mkdir(parents=True)
        (legacy / "data" / "studio.db").write_text("db", encoding="utf-8")
        for patcher in self._frozen("darwin"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        first = paths.USER_ROOT
        self._reload()
        self.assertEqual(paths.USER_ROOT, first)
        self.assertTrue((first / "data" / "studio.db").is_file())

    def test_occupied_target_not_migrated(self):
        """新根已被用户建过（有内容）：不动旧目录，两份数据都保留。"""
        legacy = self.home / "Library" / "Application Support" / "EaselMotionStudio"
        (legacy / "data").mkdir(parents=True)
        (legacy / "data" / "studio.db").write_text("old", encoding="utf-8")
        target = self.home / "Downloads" / "EaselMotionStudio"
        target.mkdir(parents=True)
        (target / "userfile").write_text("mine", encoding="utf-8")
        paths._migrate_legacy_root(target)
        self.assertEqual((target / "userfile").read_text(encoding="utf-8"), "mine")
        self.assertTrue((legacy / "data" / "studio.db").is_file())

    def test_no_legacy_is_noop(self):
        """全新机器没有旧目录：不创建多余的东西，也不报错。"""
        target = self.home / "Downloads" / "EaselMotionStudio"
        paths._migrate_legacy_root(target)
        self.assertFalse(target.exists())

    def test_env_override_wins(self):
        """EASEL_USER_ROOT 优先：便携/多实例场景可指到任意目录。"""
        portable = Path(self.tempdir.name) / "portable"
        with patch.dict("os.environ", {"EASEL_USER_ROOT": str(portable)}):
            self._reload()
            self.assertEqual(paths.USER_ROOT, portable)


if __name__ == "__main__":
    unittest.main()
