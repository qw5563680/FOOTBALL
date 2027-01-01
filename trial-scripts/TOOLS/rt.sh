#!/bin/bash
# rt.sh <源码目录> <日志> tests...   断网跑单元测试（任务单窗口用）
# PY 指向装好项目依赖的 python；机器上默认给提交签名，断网时签不了，所以不读全局 git 配置。
src=$1; log=$2; shift 2
cd "$src" || exit 2
export GIT_CONFIG_GLOBAL=/dev/null PYTHONPATH=$src/src GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid
unshare -rn "${PY:-python3}" -m pytest -o addopts= -q --maxfail=60 "$@" > "$log" 2>&1
echo "rc=$?" >> "$log"
