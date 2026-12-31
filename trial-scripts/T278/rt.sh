#!/bin/bash
# 用法：PY=<装好依赖的 python> rt.sh <源码目录> <日志> <测试文件...>；断网跑，临时目录随测随删。源码目录要是一个 git 仓库（有一次提交就行）
cd "$1"; log=$2; shift 2
export GIT_CONFIG_GLOBAL=/dev/null PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD/src GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
unshare -rn "$PY" -B -m pytest -q --maxfail=60 -p no:cacheprovider -o tmp_path_retention_policy=failed --tb=short "$@" > "$log" 2>&1
echo "rc=$?" >> "$log"
