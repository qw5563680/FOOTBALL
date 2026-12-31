#!/bin/bash
# 只取每月复盘要用的那几块存档，约 1.1 GB。用法：bash get_arc.sh <新的空文件夹> <数据提交>
set -e
mkdir -p "$1"; cd "$1"; git init -q .
git remote add origin https://github.com/qw5563680/FOOTBALL
git config remote.origin.promisor true; git config remote.origin.partialclonefilter blob:none
git fetch -q --depth=1 --filter=blob:none origin "$2"
git sparse-checkout set --no-cone '/*.json' '/scoreboard/*' '/forecasts/*' '/sfc/*' '/state/odds/2026-11.jsonl' '/state/odds/2026-12.jsonl' '/state/sfc/*'
git checkout -q FETCH_HEAD
