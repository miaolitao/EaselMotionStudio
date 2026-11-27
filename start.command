#!/bin/zsh
cd "$(dirname "$0")" || exit 1
# Finder 启动的 shell 没有 Homebrew 的 PATH，这里补上，双击也能找到 ffmpeg。
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3 >/dev/null 2>&1; then
  echo "找不到 python3：请先安装 Python 3.9+（https://www.python.org/downloads/）"
  read -r "?按回车退出"
  exit 1
fi
exec python3 server/main.py