# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec：Easel Motion Studio 桌面壳（macOS / Windows 共用）。

- 只读资源进包：app/（UI）、assets/（字体+片头音轨）、templates/、workflows/、
  publish/shared/scripts/（扫码登录/发布脚本）、ffmpeg/ffprobe（可选）；
- 不进包：playwright/Chromium、faster-whisper/模型、用户数据（data/）——
  这些保持"首次使用时安装/自动生成"，安装包才压得下来；
- 用户数据在打包态由 server/paths.py 指到平台用户目录，升级不丢数据。
"""

import os
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(SPECPATH)  # noqa: F821 - PyInstaller 注入


def _log(message: str) -> None:
    """Windows CI 管道默认 cp1252，中文 print 会 UnicodeEncodeError 直接炸构建。

    统一走这里的兜底输出：编码不支持时降级替换，不让打印日志杀掉打包。
    """
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode("ascii", "replace").decode("ascii"))


def ffmpeg_binaries() -> list[tuple[str, str]]:
    """收集随包分发的 ffmpeg/ffprobe。

    优先级：环境变量 EASEL_FFMPEG_BUNDLE_DIR > 用户静态目录（~/tools/ffmpeg-static）
    > PATH 上的 ffmpeg（连带同目录 ffprobe）。找不到就跳过——应用仍可运行，
    preflight 会提示，用户可在设置里填自己的 ffmpeg。
    """
    base = os.environ.get("EASEL_FFMPEG_BUNDLE_DIR", "").strip()
    if not base:
        for candidate in (Path.home() / "tools" / "ffmpeg-static" / "bin",):
            if (candidate / "ffmpeg").is_file() or (candidate / "ffmpeg.exe").is_file():
                base = str(candidate)
                break
    if not base:
        found = shutil.which("ffmpeg")
        if found:
            base = str(Path(found).parent)
    if not base:
        _log("[spec] 未找到可捆绑的 ffmpeg：安装包不含 ffmpeg，首次渲染前需安装/配置")
        return []
    binaries = []
    for name in ("ffmpeg", "ffprobe"):
        for suffix in ("", ".exe"):
            candidate = Path(base) / (name + suffix)
            if candidate.is_file():
                binaries.append((str(candidate), "."))
                break
    _log(f"[spec] 捆绑 ffmpeg：{base} → {[(os.path.basename(s), d) for s, d in binaries]}")
    return binaries


a = Analysis(
    ["server/desktop.py"],
    pathex=[str(ROOT)],
    binaries=ffmpeg_binaries(),
    datas=[
        (str(ROOT / "app"), "app"),
        (str(ROOT / "assets"), "assets"),
        (str(ROOT / "templates"), "templates"),
        (str(ROOT / "workflows"), "workflows"),
        (str(ROOT / "publish" / "shared" / "scripts"), "publish/shared/scripts"),
        (str(ROOT / ".env.example"), ".env.example"),
    ],
    hiddenimports=["pywebview"],
    excludes=[
        "numpy",
        "tkinter",
        "matplotlib",
        "pytest",
        "setuptools",
        "pip",
        "faster_whisper",
        "cv2",
        "scipy",
        "pandas",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EaselMotionStudio",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # 桌面壳不要控制台窗口
    icon=str(ROOT / "assets" / "logo" / "icon.ico"),  # Windows
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="EaselMotionStudio",
)
# macOS：把 COLLECT 目录收进 .app 束（Windows 跳过，直接用目录/NSIS 打安装器）
if platform.system() == "Darwin":
    bundle = BUNDLE(
        coll,
        name="EaselMotionStudio.app",
        icon=str(ROOT / "assets" / "logo" / "icon.icns"),  # macOS Dock/访达图标
        info_plist={
            "CFBundleName": "Easel Motion Studio",
            "CFBundleDisplayName": "Easel Motion Studio",
            "CFBundleIdentifier": "com.easelmotion.studio",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
        },
    )
