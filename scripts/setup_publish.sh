#!/bin/zsh
# 一键发布 / 扫码登录的环境自举：创建本仓库 .venv 并装好 playwright + biliup。
# Windows 用户手动执行（见 requirements-publish.txt 头部注释）。
set -e
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/python ]; then
  echo "[setup] 创建 .venv …"
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv
  else
    python3 -m venv .venv
  fi
fi

echo "[setup] 安装发布依赖 …"
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r requirements-publish.txt

echo "[setup] 安装 playwright 浏览器（已有缓存会秒过）…"
.venv/bin/playwright install chromium

echo "[setup] 完成。回到应用「账号登录」页即可扫码；B 站投稿由 .venv/bin/biliup 提供。"
