#!/usr/bin/env python3
"""集中管理三种根目录：只读资源根、内部数据根、产物根。

开发态（python3 server/main.py）：资源根/数据根指向仓库根，行为与历史版本完全一致。
打包态（PyInstaller --frozen）：
  - 资源根 = ``sys._MEIPASS``（app/、assets/、templates/、workflows/、发布脚本，
    只读，随安装包分发）
  - 数据根 = 平台标准应用数据目录（macOS: ~/Library/Application Support，
    Windows: %APPDATA%）。数据库、登录态、.env 这类内部数据放这里：
    系统约定俗成的位置，覆盖安装/升级都不会碰，用户也不需要去翻它。
  - 产物根（用户作品/成片）单独落到用户看得到的地方，方便手动备份/拷走：
      macOS   ~/Downloads/EaselMotionStudio/projects
      Windows C:\\EaselMotionStudio\\projects
    只挪「生成的视频及其过程产物」，不挪数据库。想改地方用设置页的
    「产物路径」，或环境变量 ``EASEL_OUTPUT_ROOT``。

各模块不要自己再算 ``parents[1]``，统一从这里拿。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "EaselMotionStudio"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _is_windows() -> bool:
    """是否 Windows。用 sys.platform 判，不用 os.name——pathlib.Path 按 os.name
    选 flavour，测试在 POSIX 机器上模拟 Windows 时 patch os.name 会让 Path
    本身开始构造 WindowsPath 直接崩。（Windows 上 sys.platform 是 win32/win11
    这类；"nt" 是兼容写法。）"""
    platform = sys.platform.lower()
    return platform.startswith(("win", "nt")) or os.name == "nt"


def resource_root() -> Path:
    """只读资源根：静态 UI、字体、模板、工作流、发布脚本。"""
    if _is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def user_root() -> Path:
    """内部数据根：data/（数据库、账号登录态）与用户 .env 都在这里。

    保持平台标准位置——数据库和配置是应用内部状态，不该摊在用户的
    下载/C 盘里；用户看得见的那份是产物根（见 ``output_root``）。
    """
    override = os.environ.get("EASEL_USER_ROOT")
    if override:
        return Path(override).expanduser()
    if _is_frozen():
        home = Path.home()
        if sys.platform == "darwin":
            base = home / "Library" / "Application Support"
        elif _is_windows():
            base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        else:
            base = home / ".local" / "share"
        return base / APP_NAME
    return Path(__file__).resolve().parents[1]


def output_root() -> Path | None:
    """打包态默认产物根（用户可见：macOS 下载 / Windows C 盘）。

    只影响「生成的视频和过程产物」的默认存放位置；返回 None 表示沿用
    仓库/数据目录（开发态）。用户在设置页改过路径后以设置为准
    （workspace.projects_root 的优先级更高）。
    """
    override = os.environ.get("EASEL_OUTPUT_ROOT")
    if override:
        return Path(override).expanduser()
    if not _is_frozen():
        return None
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Downloads" / APP_NAME / "projects"
    if _is_windows():
        return Path("C:/") / APP_NAME / "projects"
    return home / "EaselMotionStudio" / "projects"


# 模块级常量：老代码与测试都按"模块属性可 patch"的约定来，保持属性形态。
RESOURCE_ROOT = resource_root()
USER_ROOT = user_root()
OUTPUT_ROOT = output_root()
