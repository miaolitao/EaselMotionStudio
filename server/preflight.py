#!/usr/bin/env python3
"""Startup dependency checks with actionable, non-fatal messages."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

try:
    from . import paths
except ImportError:  # running from server/ directly
    import paths  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）


def _module_missing(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is None
    except (ImportError, ValueError):
        return True


def checks() -> list[str]:
    """Return human-readable problems; empty means the core pipeline is ready."""
    problems: list[str] = []
    if sys.version_info < (3, 9):
        problems.append(
            f"Python {sys.version.split()[0]} 太旧：请安装 Python 3.9+（推荐 3.11/3.12）"
        )
    for module, package, reason in (
        ("PIL", "Pillow", "睡前故事渲染 / 封面 / QC"),
        ("numpy", "numpy", "睡前故事画面调色"),
    ):
        if _module_missing(module):
            problems.append(
                f"缺少 {package}（{reason}）：在项目根目录运行 "
                f"python3 -m pip install -r requirements.txt"
            )
    for binary, label in (("EASEL_FFMPEG", "ffmpeg"), ("EASEL_FFPROBE", "ffprobe")):
        configured = os.environ.get(binary) or label
        if not shutil.which(configured) and not Path(configured).is_file():
            problems.append(
                f"找不到 {label}（当前配置：{configured}）：安装 ffmpeg 并确保它在 PATH 中，"
                "或在「设置 → 本地运行时」填写绝对路径"
            )
    fonts = [
        ROOT / "assets" / "fonts" / "NotoSansSC-Black.ttf",
        ROOT / "assets" / "fonts" / "MaShanZheng.ttf",
    ]
    missing_fonts = [path.name for path in fonts if not path.is_file()]
    if missing_fonts:
        problems.append(
            f"缺少内置字体 {', '.join(missing_fonts)}（assets/fonts/）；"
            "睡前故事字幕会无法渲染"
        )
    return problems


def optional() -> list[str]:
    """Optional packages that only enable extra engines/features."""
    notes = []
    if _module_missing("pypinyin"):
        notes.append("未安装 pypinyin：接入 ASR 后做同音字比对时不可用（可选）")
    if shutil.which("edge-tts") is None:
        notes.append("未安装 edge-tts：Edge TTS 引擎不可用（可选）")
    if _module_missing("faster_whisper"):
        notes.append("未安装 faster-whisper：ASR 不可用（可选，默认用文稿对齐）")
    notes.extend(publish_notes())
    return notes


def publish_notes() -> list[str]:
    """扫码登录 / 一键发布是可选能力：脚本、解释器、biliup 缺一样少一个平台。"""
    notes: list[str] = []
    try:
        from . import accounts  # noqa: PLC0415 - 延迟导入，避免无谓的启动开销
    except ImportError:  # running from server/ directly
        try:
            import accounts  # type: ignore
        except ImportError:
            return notes
    try:
        scripts = accounts.scripts_root()
        required = ["xhs_publish.py", "douyin_publish.py", "web_publisher.py",
                    "bili_login.py", "weixin_mp_stats.py"]
        missing = [name for name in required if not (scripts / name).is_file()]
        if missing:
            notes.append(
                f"发布脚本不全（{', '.join(missing)}，当前目录 {scripts}）："
                "扫码登录/一键发布不可用；本仓库 publish/shared/scripts/ 应包含全部脚本"
            )
        elif accounts.scripts_source() == "legacy":
            notes.append(f"发布脚本正在使用旧项目目录（{scripts}）；本仓库自带脚本缺失，建议保留 publish/shared/scripts/")
        python = accounts.publish_python()
        has_playwright = accounts._has_playwright(python)
        if not has_playwright:
            notes.append(
                f"{python} 里没有 playwright：扫码登录/一键发布不可用；"
                "运行 scripts/setup_publish.sh（或 python3 -m venv .venv && .venv/bin/pip install -r requirements-publish.txt && .venv/bin/playwright install chromium）"
            )
        elif not accounts.biliup_bin():
            notes.append("未找到 biliup：B 站投稿不可用，其余平台扫码登录不受影响（.venv/bin/pip install biliup）")
    except Exception as error:  # noqa: BLE001 - 体检失败只影响提示，不拦启动
        notes.append(f"发布能力体检失败（不影响其他功能）：{error}")
    return notes


def report() -> None:
    for problem in checks():
        print(f"[preflight] ⚠ {problem}", flush=True)
    for note in optional():
        print(f"[preflight] · {note}", flush=True)