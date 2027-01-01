#!/bin/bash
# 把清单里的技术分片从项目自己的公开存档下下来（只读）。用法：dl.sh <名单> <出口文件夹>
cd "$2" || exit 1
fetch() { [ -s "$2" ] || curl -sSL --retry 3 --max-time 120 -o "$2" "https://github.com/qw5563680/FOOTBALL/releases/download/$1/$2"; }
export -f fetch
awk '{print $1" "$2}' "$1" | xargs -P 6 -n 2 bash -c 'fetch "$0" "$1"'
echo done > "$2/.done"
