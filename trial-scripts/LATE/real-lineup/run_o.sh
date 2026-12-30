#!/bin/bash
# 用法：run_o.sh <SP> <口子 0|1|2|3> <输出名> <周一,周一,…>：断网，一个进程，用 tk273/stk_o（主干 b3e3e8c4＋T268 附二＋T269 附二＋量数的口子）
SP=$1; cd /tmp || exit 9
if [ "$2" = "0" ]; then unset ZUCAI_ORACLE_LINEUP; else export ZUCAI_ORACLE_LINEUP=$2; fi
PYTHONPATH=$SP/tk273/stk_o/src OMP_NUM_THREADS=3 timeout 7000 unshare -rn $SP/prodB/bin/python -B $SP/tk273/scripts/try_o.py $SP/chk1211/restored_after/zucai.db $SP/tk273/out/$3.jsonl $4 < /dev/null > $SP/tk273/out/$3.log 2>&1
echo "退出码 $?" >> $SP/tk273/out/$3.log
