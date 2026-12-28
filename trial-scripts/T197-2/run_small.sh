#!/bin/bash
# 用法：run_small.sh <SP> <清单文件> <输出文件> [并行数]
SP=$1; LIST=$2; OUT=$3; N=${4:-3}
[ -s "$LIST" ] && [ "${LIST:0:1}" = / ] && [ "${OUT:0:1}" = / ] || { echo "清单和输出都要写全路径，清单不能空（空了会跑全量，把盘撑满）"; exit 8; }
cd $SP/tk1972/x || exit 9
env -u GITHUB_ACTIONS GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null PYTHONPATH=$SP/tk1972/x/src timeout 900 unshare -rn $SP/prodB/bin/python -B -m pytest -p no:cacheprovider -W ignore -q -x --maxfail=400 -n $N --basetemp=$SP/tk1972/pt -o tmp_path_retention_policy=none $(cat $LIST) < /dev/null > $OUT 2>&1
echo "退出码 $?" >> $OUT
rm -rf $SP/tk1972/pt
