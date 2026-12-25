#!/bin/bash
# 在一棵代码树上断网跑一批现有测试；结果写到文件。
SP="$1"; ROOT="$2"; NAME="$3"; shift 3
cd "$ROOT" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$ROOT/src" timeout 1500 unshare -rn $SP/prodB/bin/python -B -m pytest -q -p no:cacheprovider --basetemp=$SP/tk223/tmp/$NAME -x --maxfail=50 "$@" > $SP/tk223/out/pytest_$NAME.txt 2>&1 < /dev/null
echo "exit $?" >> $SP/tk223/out/pytest_$NAME.txt
