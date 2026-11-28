#!/usr/bin/env python3
"""集中管理两种根目录：只读资源根与用户数据根。

开发态（python3 server/main.py）：两者都指向仓库根，行为与历史版本完全一致。
打包态（PyInstaller --frozen）：
  - 资源根 = ``sys._MEIPASS``（app/、assets/、templates/、workflows/、发布脚本，
    只读，随安装包分发）
  - 数据根 = 用户看得到、升级不会碰的目录：
      macOS   ~/Downloads/EaselMotionStudio
      Windows C:\\EaselMotionStudio（C 盘根下建一个文件夹）
    数据库、项目产物、登录态、.env 都写在这里；覆盖安装/升级安装包不动这个
    目录，历史数据不再丢。（旧的 ~/Library/Application Support 与 %APPDATA%
    目录在首次启动时自动整体迁移过来，见 ``_migrate_legacy_root``。）

可用环境变量 ``EASEL_USER_ROOT`` 覆盖数据根（便携/多实例场景）。

各模块不要自己再算 ``parents[1]``，统一从这里拿。
"""

from __future__ import annotations

import os
import shutil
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


def legacy_user_root() -> Path | None:
    """升级前老版本用的数据根（Application Support / %APPDATA%），没有则 None。"""
    if not _is_frozen():
        return None
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        base = home / ".local" / "share"
    return base / APP_NAME


def _migrate_legacy_root(target: Path) -> None:
    """旧数据根存在且新根还没有数据时，把旧根整体搬过来（首次升级只做一次）。

    用户升级后打开 app，项目、数据库、登录态原地都在；搬完在旧位置留个
    指路标记，防止以后万一回退旧版本时两份数据分叉。
    """
    legacy = legacy_user_root()
    if not legacy or not legacy.is_dir():
        return
    marker = legacy / ".migrated-to-new-root"
    if marker.exists() or target.exists():
        return  # 已经搬过 / 新根已被占用（用户自己建过），都不动
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(legacy), str(target))
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            f"数据已迁移到 {target}\n", encoding="utf-8")
    except OSError:
        pass  # 搬不动（权限/占用）就继续用旧目录，功能不受影响


def user_root() -> Path:
    """可写数据根：data/（数据库、项目产物、账号登录态）与用户 .env 都在这里。"""
    override = os.environ.get("EASEL_USER_ROOT")
    if override:
        return Path(override).expanduser()
    if _is_frozen():
        home = Path.home()
        if sys.platform == "darwin":
            target = home / "Downloads" / APP_NAME
        elif os.name == "nt":
            # C 盘根下建 EaselMotionStudio；C 盘不可写（少见的企业限制盘）就退回旧目录
            target = Path("C:/") / APP_NAME
        else:
            target = home / "EaselMotionStudio"
        if os.name == "nt":
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError:
                return legacy_user_root() or target
        else:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        _migrate_legacy_root(target)
        return target
    return Path(__file__).resolve().parents[1]


# 模块级常量：老代码与测试都按"模块属性可 patch"的约定来，保持属性形态。
RESOURCE_ROOT = resource_root()
USER_ROOT = user_root()
