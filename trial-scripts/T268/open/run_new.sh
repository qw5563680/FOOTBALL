#!/bin/bash
# 用法：run_new.sh <SP> <出口名> <周一,…> <做法,…>：等松紧试验那个进程完了再开（内存只够一个）
SP=$1; while pgrep -f "alpha/alpha2.py" > /dev/null; do sleep 5; done
cd $SP/alpha/x; export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 PYTHONPATH=$SP/alpha/x/src
timeout 6900 unshare -rn $SP/prodB/bin/python -B $SP/open/new1.py $SP/chk1211/restored_after/zucai.db $SP/open/$2.jsonl $3 $4 < /dev/null > $SP/open/$2.log 2>&1
echo "退出码 $?" >> $SP/open/$2.log
