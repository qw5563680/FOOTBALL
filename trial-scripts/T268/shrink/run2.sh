#!/bin/bash
# 用法：run2.sh <SP> <输出名> <周一,…> <松紧,…>
SP=$1; cd $SP/alpha/x || exit 9
PYTHONPATH=$SP/alpha/x/src timeout 7100 unshare -rn $SP/prodB/bin/python -B $SP/alpha/alpha2.py $SP/chk1211/restored_after/zucai.db $SP/alpha/$2.jsonl $3 $4 < /dev/null > $SP/alpha/$2.log 2>&1
echo "退出码 $?" >> $SP/alpha/$2.log
