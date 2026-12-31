#!/bin/bash
# 断网跑几个测试文件。用法：PY=<装好依赖的 python> bash rt.sh <源码副本> <日志> <测试文件...>
cd "$1"; log=$2; shift 2
export GIT_CONFIG_GLOBAL=/dev/null PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD/src GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
unshare -rn "${PY:-python}" -B -m pytest -q --maxfail=60 -p no:cacheprovider --tb=short "$@" > "$log" 2>&1
echo "rc=$?" >> "$log"
