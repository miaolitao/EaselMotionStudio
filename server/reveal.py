#!/usr/bin/env python3
"""在系统文件管理器里打开 / 定位产物目录（macOS Finder、Windows 资源管理器、Linux 文件管理器）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


class RevealError(RuntimeError):
    """路径不存在，或系统里没有可用的打开命令。"""


def _command(target: Path, select: bool) -> list[str]:
    if sys.platform == "darwin":
        return ["open", "-R", str(target)] if select else ["open", str(target)]
    if os.name == "nt":
        return ["explorer", f"/select,{target}" if select else str(target)]
    return ["xdg-open", str(target.parent if select else target)]


def reveal(path: Path) -> dict:
    """在文件管理器里打开目录；传文件时定位选中该文件。

    只负责「叫起系统命令」，不等待、不读输出：打开窗口是给用户看的，
    服务端不能被它阻塞（沙箱/无头环境下失败也要立刻返回）。
    """
    if not path.exists():
        raise RevealError("这个目录还没有生成，先跑一次对应的步骤")
    is_file = path.is_file()
    target = path.parent if is_file else path
    command = _command(path, is_file)
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except FileNotFoundError as error:
        raise RevealError(f"系统里没有 {command[0]} 命令，无法打开文件夹") from error
    except OSError as error:
        raise RevealError(f"打开文件夹失败：{error}") from error
    return {"ok": True, "path": str(target), "target": str(path), "is_file": is_file}
