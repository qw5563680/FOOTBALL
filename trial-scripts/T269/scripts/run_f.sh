#!/bin/bash
# 用法：run_c.sh <SP> <输出名> <周一,周一,…>：断网，一个进程，用 run_src 那份快照
SP=$1; cd /tmp || exit 9
PYTHONPATH=$SP/tk269/run_src_f/src OMP_NUM_THREADS=3 timeout 7000 unshare -rn $SP/prodB/bin/python -B $SP/tk269/scripts/try_f.py $SP/chk1211/restored_after/zucai.db $SP/tk269/out/$2.jsonl $3 < /dev/null > $SP/tk269/out/$2.log 2>&1
echo "退出码 $?" >> $SP/tk269/out/$2.log
