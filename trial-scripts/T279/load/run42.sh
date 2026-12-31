#!/bin/bash
# 照每天那条链并一趟队 → 54 支国家队归并一趟 → 装 42 个赛事的 107 页 → 再并一趟 → 看哪些没认出来。只在副本上跑，断网。
# 用法：run42.sh <装好名单和 42 个赛事的仓库副本> <库的副本.db> <第 616 班的 zip> <rows616.jsonl> <T237-3/load_pages.py> <python>
set -e
W=$1; DB=$2; ZIP=$3; ROWS=$4; LOAD=$5; PY=$6; H=$(cd "$(dirname "$0")" && pwd)
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$W/src; cd "$W"; P="unshare -rn $PY -B"
CODES=11,12,20,24,25,27,28,29,31,33,35,36,533,534,536,541,768,772,806,849,856,858,859,860,869,885,913,1008,1024,1028,1038,1043,1089,1123,1129,1132,1162,1169,1186,1207,1214,1247
$P "$H/merge.py" "$DB" t42-1
$P "$H/scoped.py" "$DB" t42-s1
$P "$LOAD" "$DB" $CODES "$ZIP"
$P "$H/merge.py" "$DB" t42-2
$P "$H/look42.py" "$DB" "$ROWS"
