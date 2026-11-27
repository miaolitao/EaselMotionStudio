#!/usr/bin/env python3
"""桌面壳：pywebview 原生窗口 + 本地服务线程（PyInstaller 打包入口）。

浏览器模式（start.command / start.bat / python3 server/main.py）行为不变；
这个入口是给安装包用的：服务线程 + 原生 WebView 窗口，进程内一站式。

打包（见 desktop.spec / scripts/build_desktop.sh）：
  - 只读资源（app/、assets/、templates/、workflows/、发布脚本、ffmpeg/ffprobe）
    由 spec 放进包内资源根（sys._MEIPASS），server/paths.py 自动识别；
  - 用户数据（数据库、项目产物、账号登录态、.env）落在平台用户目录，
    升级/重装不会碰。
"""

from __future__ import annotations

import multiprocessing
import sys
import threading


def _run_server() -> None:
    try:
        from server import main as server_main
    except ImportError:  # 直接以脚本运行（打包态）
        import main as server_main  # type: ignore
    server = server_main.create_server()
    server.serve_forever()


def main() -> None:
    multiprocessing.freeze_support()  # macOS spawn + Windows：渲染多进程必需

    if "--headless" in sys.argv:
        # 冒烟/CI：只起服务不开窗口
        _run_server()
        return

    try:
        import webview
    except ImportError:
        print("缺少 pywebview：python3 -m pip install -r requirements-desktop.txt")
        sys.exit(1)

    threading.Thread(target=_run_server, name="easel-server", daemon=True).start()
    webview.create_window(
        "Easel Motion Studio",
        "http://127.0.0.1:8765",
        width=1440,
        height=900,
        min_size=(1100, 700),
    )
    webview.start()


if __name__ == "__main__":
    main()
