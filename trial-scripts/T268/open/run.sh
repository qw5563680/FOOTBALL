#!/bin/bash
# 用法：run.sh <SP> <出口名> <年-月,…> [脚本名]
SP=$1; cd $SP/tk268/x; export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH=$SP/tk268/x/src
timeout 7000 unshare -rn $SP/prodB/bin/python -B $SP/open/${4:-open1.py} $SP/chk1211/restored_after/zucai.db $SP/open/$2.jsonl $3 < /dev/null > $SP/open/$2.log 2>&1
echo "退出码 $?" >> $SP/open/$2.log
