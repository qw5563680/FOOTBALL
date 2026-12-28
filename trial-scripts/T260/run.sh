#!/bin/bash
# 用法：PY=<装好依赖的 python> run.sh <树的绝对路径> <测试文件…>（断网、单独的临时目录；没给测试就停，免得跑全套）
t=$1; shift; cd "$t" || exit 1; [ $# -gt 0 ] || { echo 没给测试; exit 1; }
B=$(mktemp -d); trap 'rm -r "$B"' EXIT
env -u GITHUB_ACTIONS GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null PYTHONPATH=$t/src timeout 900 unshare -rn "$PY" -B -m pytest -q -p no:cacheprovider -W ignore --basetemp="$B/bt" -o tmp_path_retention_policy=none "$@" < /dev/null
