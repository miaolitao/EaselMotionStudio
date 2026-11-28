#!/usr/bin/env python3
"""目录规范：数据根（DB/配置/登录态）留系统标准目录，产物根默认到用户可见目录。

按 macOS/Windows 应用设计规范：
- 内部数据（数据库、登录态、.env）→ ~/Library/Application Support（Win: %APPDATA%），
  升级/覆盖安装天然不会碰；
- 用户作品（成片/过程产物）→ macOS 下载、Windows C 盘，找得到、好备份；
- 两者都可用环境变量覆盖（便携/多实例）。
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import paths


class UserRootTests(unittest.TestCase):
    """数据根：始终在系统标准应用数据目录，开发态在仓库根。"""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.home = Path(self.tempdir.name) / "home"
        self.home.mkdir()
        self.addCleanup(self._reload)  # 每个用例结束恢复真实求值

    def _reload(self):
        importlib.reload(paths)

    def _frozen(self, platform):
        # patch sys 模块属性（reload 后依然生效）；paths._is_frozen 读的就是它们。
        # frozen 时 resource_root 走 sys._MEIPASS：给个本机临时路径，Windows 模拟
        # （os.name="nt"）下也不会试图构造 WindowsPath。
        meipass = self.tempdir.name
        return [patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", platform),
                patch.object(sys, "_MEIPASS", meipass, create=True),
                patch.object(Path, "home", return_value=self.home)]

    def test_frozen_mac_data_in_application_support(self):
        """打包态 macOS：数据库/配置在 Application Support——升级不会碰的目录。"""
        for patcher in self._frozen("darwin"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        self.assertEqual(paths.USER_ROOT,
                         self.home / "Library" / "Application Support" / "EaselMotionStudio")

    def test_frozen_windows_data_in_appdata(self):
        """打包态 Windows：数据库/配置在 %APPDATA%。"""
        for patcher in self._frozen("nt"):
            patcher.start()
            self.addCleanup(patcher.stop)
        with patch.dict("os.environ", {"APPDATA": str(self.home / "AppData" / "Roaming")}):
            self._reload()
            self.assertEqual(paths.USER_ROOT,
                             self.home / "AppData" / "Roaming" / "EaselMotionStudio")

    def test_env_override_wins_for_user_root(self):
        """EASEL_USER_ROOT 优先：便携/多实例可指到任意目录。"""
        portable = Path(self.tempdir.name) / "portable"
        with patch.dict("os.environ", {"EASEL_USER_ROOT": str(portable)}):
            self._reload()
            self.assertEqual(paths.USER_ROOT, portable)


class OutputRootTests(UserRootTests):
    """产物根：用户作品落到用户看得见、好备份的地方（复用 _frozen 基建）。"""

    def test_frozen_mac_output_in_downloads(self):
        """打包态 macOS：成片/过程产物默认在下载目录，用户找得到。"""
        for patcher in self._frozen("darwin"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        self.assertEqual(paths.OUTPUT_ROOT,
                         self.home / "Downloads" / "EaselMotionStudio" / "projects")

    def test_frozen_windows_output_on_c_drive(self):
        """打包态 Windows：产物默认在 C 盘根的 EaselMotionStudio\\projects。"""
        for patcher in self._frozen("nt"):
            patcher.start()
            self.addCleanup(patcher.stop)
        self._reload()
        self.assertEqual(paths.OUTPUT_ROOT, Path("C:/") / "EaselMotionStudio" / "projects")

    def test_dev_mode_output_is_none(self):
        """开发态不启用独立产物根：沿用仓库 data/projects，行为与历史版本一致。"""
        self._reload()
        self.assertIsNone(paths.OUTPUT_ROOT)

    def test_env_override_wins_for_output_root(self):
        """EASEL_OUTPUT_ROOT 优先于平台默认。"""
        custom = Path(self.tempdir.name) / "big-disk" / "easel"
        with patch.dict("os.environ", {"EASEL_OUTPUT_ROOT": str(custom)}):
            self._reload()
            self.assertEqual(paths.OUTPUT_ROOT, custom)


class WorkspaceDefaultTests(unittest.TestCase):
    """workspace 的默认产物根取 paths.OUTPUT_ROOT；DB 始终留在数据根。"""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.home = Path(self.tempdir.name) / "home"
        self.home.mkdir()

    def test_frozen_default_projects_dir_is_output_root(self):
        """打包态：默认产物根 = OUTPUT_ROOT（下载/C 盘），不是数据目录里的 projects。"""
        import shutil
        from server import workspace
        saved = (workspace.DEFAULT_PROJECTS_DIR, workspace.PROJECTS_DIR, workspace.DATA_DIR)
        try:
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "platform", "darwin"), \
                 patch.object(Path, "home", return_value=self.home), \
                 patch.dict("os.environ", {}, clear=False):
                import importlib
                importlib.reload(paths)
                importlib.reload(workspace)
                expected = self.home / "Downloads" / "EaselMotionStudio" / "projects"
                self.assertEqual(workspace.DEFAULT_PROJECTS_DIR, expected)
                # 数据库仍在系统数据目录——不往外拿
                self.assertEqual(workspace.DATA_DIR,
                                 self.home / "Library" / "Application Support"
                                 / "EaselMotionStudio" / "data")
        finally:
            importlib.reload(paths)
            importlib.reload(workspace)
            workspace.DEFAULT_PROJECTS_DIR, workspace.PROJECTS_DIR, workspace.DATA_DIR = saved

    def test_projects_root_falls_back_to_default_output(self):
        """没设置过产物路径时，生效根 = DEFAULT_PROJECTS_DIR（打包态即下载目录）。"""
        from server import workspace, store
        saved = (workspace.DEFAULT_PROJECTS_DIR, workspace.PROJECTS_DIR, workspace.DATA_DIR,
                 store.DATA_DIR, store.DB_PATH)
        tmp = Path(self.tempdir.name)
        try:
            output = tmp / "downloads" / "projects"
            appsupport = tmp / "appsupport"
            workspace.DEFAULT_PROJECTS_DIR = output
            # 打包态二者相等（PROJECTS_DIR = DEFAULT_PROJECTS_DIR = 下载目录）
            workspace.PROJECTS_DIR = output
            workspace.DATA_DIR = appsupport / "data"
            store.DATA_DIR = workspace.DATA_DIR
            store.DB_PATH = store.DATA_DIR / "studio.db"
            store.init_db()
            workspace._clear_root_cache()
            self.assertEqual(workspace.projects_root(), output)
        finally:
            (workspace.DEFAULT_PROJECTS_DIR, workspace.PROJECTS_DIR, workspace.DATA_DIR,
             store.DATA_DIR, store.DB_PATH) = saved
            workspace._clear_root_cache()


if __name__ == "__main__":
    unittest.main()
