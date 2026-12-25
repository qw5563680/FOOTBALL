#!/bin/bash
# 整套现有测试断网跑一遍（不中途停；每个测试跑完就删它的临时目录，省磁盘），结果写到文件。
# 用法：run_full.sh <SP> <代码树> <名字> <T223_TREE 的值>
SP="$1"; ROOT="$2"; NAME="$3"; TREE="$4"
cd "$ROOT" && T223_TREE="$TREE" PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$ROOT/src" timeout 3000 unshare -rn $SP/prodB/bin/python -B -m pytest -q -p no:cacheprovider -o tmp_path_retention_policy=failed --basetemp=$SP/tk223/tmp/$NAME --maxfail=100000 tests > $SP/tk223/out/full_$NAME.txt 2>&1 < /dev/null
echo "exit $?" >> $SP/tk223/out/full_$NAME.txt
rm -rf $SP/tk223/tmp/$NAME
