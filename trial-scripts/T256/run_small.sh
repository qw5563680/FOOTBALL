#!/bin/bash
# 用法：run_small.sh <SP> <清单文件> <输出文件> [并行数]
SP=$1; LIST=$2; OUT=$3; N=${4:-3}
cd $SP/tk256/x || exit 9
env -u GITHUB_ACTIONS GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null PYTHONPATH=$SP/tk256/x/src timeout 1500 unshare -rn $SP/prodB/bin/python -B -m pytest -p no:cacheprovider -W ignore -q -x --maxfail=400 -n $N --basetemp=$SP/tk256/pt -o tmp_path_retention_policy=none $(cat $LIST) < /dev/null > $OUT 2>&1
echo "退出码 $?" >> $OUT
rm -rf $SP/tk256/pt
