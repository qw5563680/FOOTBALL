#!/bin/bash
# T246 写单时试合并用（头一版，只带 stats_direct.py 那一处改法）：主干加那一处改法，拼成一个只在本地的提交（不推、不动任何分支），
# 后来又照同样的做法把三个文件一起拼了一遍（改法＋docs/ARCHITECTURE.md 第 1232 行后面两行＋测试文件），结果写在 HANDOVER.md。
# 再和开着的每一张 PR 的头各试合并一遍，只看冲不冲突。不执行项目程序。
# 用法：在仓库的本地克隆里跑  bash try_merge.sh <放临时文件的空目录>
set -eu
W=$1
M=c4d8997ad9ac72d2d465fdc90bfa95c4a37cb4ed
export GIT_INDEX_FILE=$W/index
git show $M:src/zucai/stats_direct.py > $W/stats_direct_main.py
python3 -I "$(dirname "$0")/apply_fix.py" $W/stats_direct_main.py $W/stats_direct_fix.py
git read-tree $M
B=$(git hash-object -w $W/stats_direct_fix.py)
git update-index --cacheinfo 100644,$B,src/zucai/stats_direct.py
T=$(git write-tree)
C=$(git -c user.name=trial -c user.email=trial commit-tree $T -p $M -m "T246 试改法（只在本地，不推）")
echo "试改提交 $C 树 $T"
for n in 542 545 546 548 549 550 551 552 388; do
  h=$(git ls-remote origin refs/pull/$n/head | cut -f1)
  git fetch -q origin refs/pull/$n/head
  if X=$(git merge-tree --write-tree $C $h 2>&1); then echo "#$n $h 不冲突 树 $X"; else echo "#$n $h 冲突 $(echo "$X" | grep -c CONFLICT) 处"; fi
done
