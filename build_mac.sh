#!/bin/bash
set -e
cd "$(dirname "$0")"
PY="$(command -v python3)"

echo "==> 检查 PyInstaller"
"$PY" -m pip show pyinstaller >/dev/null 2>&1 || "$PY" -m pip install pyinstaller

echo "==> 清理旧构建"
rm -rf build dist 自嘲熊.app

echo "==> 打包 自嘲熊.app（含 assets 全部素材：图集 / v2 动作包 / 音效 / 图标）"
"$PY" -m PyInstaller --noconfirm --clean --windowed --name 自嘲熊 \
  --paths .deps \
  --hidden-import AppKit --hidden-import Foundation --hidden-import Quartz \
  --hidden-import objc --hidden-import PIL \
  --add-data "assets:assets" \
  --osx-bundle-identifier com.bearpet.zichao \
  main.py

echo "==> 写入版本信息"
STAMP="$(date '+%Y-%m-%d %H:%M:%S')"
GIT="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
printf 'built: %s\ncommit: %s\n' "$STAMP" "$GIT" \
  > "dist/自嘲熊.app/Contents/Resources/BUILD.txt"

echo "==> 清理并签名"
find "dist/自嘲熊.app" -name '.DS_Store' -delete 2>/dev/null || true
xattr -cr "dist/自嘲熊.app" 2>/dev/null || true
codesign --force --deep -s - "dist/自嘲熊.app" 2>/dev/null || true
cp -R "dist/自嘲熊.app" .

echo "==> 完成：自嘲熊.app  (commit $GIT)"
echo "    构建时间 $STAMP"
