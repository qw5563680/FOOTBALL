#!/bin/bash
# 用法：run.sh <SP> <脚本全路径> <日志> 参数…（断网，只读）；SRC 可换源码
SP=$1; S=$2; L=$3; shift 3; cd $SP/t280
PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=${T:-2} PYTHONPATH=${SRC:-/home/user/FOOTBALL/src}:$SP/t279:$SP/t280 unshare -rn $SP/prodB/bin/python -B $S "$@" > $L 2>&1
echo "退出码 $?" >> $L
