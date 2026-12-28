#!/bin/bash
# 等前一份清单取完再取下一份（同一时间只有一个在取，间隔不变）：after5.sh <前一份的日志> <输出目录> <清单> <日志>
until tail -1 "$1" | grep -q '^完'; do sleep 15; done
sleep 80
exec bash "$(dirname "$0")/fetch_wiki2.sh" "$2" "$3" > "$4" 2>&1
