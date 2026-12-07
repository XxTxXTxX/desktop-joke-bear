#!/bin/bash
cd "$(dirname "$0")" || exit 1

if pgrep -f "自嘲熊.app/Contents/MacOS/自嘲熊" >/dev/null 2>&1; then
  echo "检测到 自嘲熊.app 正在运行，请先右键熊 → 退出再打包。"
  read -n 1 -s -r -p "按任意键关闭..."
  exit 1
fi

./build_mac.sh
STATUS=$?

echo
if [ $STATUS -eq 0 ]; then
  echo "打包完成，可以关闭此窗口。"
else
  echo "打包失败，请查看上面的错误信息。"
fi
read -n 1 -s -r -p "按任意键关闭..."
