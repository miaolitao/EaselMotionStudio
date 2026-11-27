#!/bin/zsh
# 打 macOS 桌面包：.app + ULMO(LZMA) dmg，最后打印体积报告。
# 用法：scripts/build_desktop.sh
# 可选：EASEL_FFMPEG_BUNDLE_DIR=/path/to/ffmpeg-static/bin 指定要捆的 ffmpeg 目录
set -e
cd "$(dirname "$0")/.."

PY="${EASEL_BUILD_PYTHON:-python3}"
VENV=".build-venv"

if [ ! -x "$VENV/bin/python" ]; then
  echo "[build] 创建构建虚拟环境 $VENV …"
  $PY -m venv "$VENV"
fi
echo "[build] 安装构建依赖 …"
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r requirements.txt -r requirements-desktop.txt

echo "[build] PyInstaller …"
"$VENV/bin/pyinstaller" desktop.spec --noconfirm --distpath dist --workpath build

APP="dist/EaselMotionStudio.app"
DMG="dist/EaselMotionStudio.dmg"
if [ ! -d "$APP" ]; then
  echo "[build] 未产出 $APP"; exit 1
fi

echo "[build] 打 ULMO(LZMA) dmg …"
rm -f "$DMG"
hdiutil create -quiet -volname "Easel Motion Studio" -srcfolder "$APP" -format ULMO -o "$DMG"

echo
echo "========== 体积报告 =========="
du -sh "$APP" "$DMG"
du -sh dist/EaselMotionStudio.app/Contents/MacOS/* 2>/dev/null | sort -rh | head -6
echo "==============================="
echo "安装包：$DMG"
