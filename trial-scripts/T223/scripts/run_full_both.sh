#!/bin/bash
# 先试改版、后主干副本，一个跑完再跑下一个。
SP="$1"
$SP/tk223/scripts/run_full.sh $SP $SP/tk223/proto fproto proto
$SP/tk223/scripts/run_full.sh $SP $SP/tk223/main0 fmain ""
echo done > $SP/tk223/out/full_done.flag
