#!/usr/bin/env python3
"""集中管理两种根目录：只读资源根与用户数据根。

开发态（python3 server/main.py）：两者都指向仓库根，行为与历史版本完全一致。
打包态（PyInstaller --frozen）：
  - 资源根 = ``sys._MEIPASS``（app/、assets/、templates/、workflows/、发布脚本，
    只读，随安装包分发）
  - 数据根 = 平台用户目录下的 ``EaselMotionStudio/data``（macOS: ~/Library/Application
    Support，Windows: %APPDATA%，Linux: ~/.local/share），数据库、项目产物、
    登录态、.env 都写在这里；升级/重装安装包不会碰用户数据。

各模块不要自己再算 ``parents[1]``，统一从这里拿。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "EaselMotionStudio"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """只读资源根：静态 UI、字体、模板、工作流、发布脚本。"""
    if _is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def user_root() -> Path:
    """可写数据根：data/（数据库、项目产物、账号登录态）与用户 .env 都在这里。"""
    if _is_frozen():
        home = Path.home()
        if sys.platform == "darwin":
            base = home / "Library" / "Application Support"
        elif os.name == "nt":
            base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        else:
            base = home / ".local" / "share"
        return base / APP_NAME
    return Path(__file__).resolve().parents[1]


# 模块级常量：老代码与测试都按"模块属性可 patch"的约定来，保持属性形态。
RESOURCE_ROOT = resource_root()
USER_ROOT = user_root()
