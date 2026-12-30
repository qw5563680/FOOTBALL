#!/bin/bash
# 用法：run_c.sh <SP> <口子 0|1|2> <输出名> <周一,…>：断网，只打印学出来的人员权重
SP=$1; cd /tmp || exit 9
if [ "$2" = "0" ]; then unset ZUCAI_ORACLE_LINEUP; else export ZUCAI_ORACLE_LINEUP=$2; fi
PYTHONPATH=$SP/tk273/stk_o/src OMP_NUM_THREADS=3 timeout 1500 unshare -rn $SP/prodB/bin/python -B $SP/tk273/scripts/coef2_o.py $SP/chk1211/restored_after/zucai.db /dev/null $4 < /dev/null > $SP/tk273/out/$3.log 2>&1
echo "退出码 $?" >> $SP/tk273/out/$3.log
