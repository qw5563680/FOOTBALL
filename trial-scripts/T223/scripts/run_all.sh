#!/bin/bash
SP="$1"; cd /tmp
for tree in main proto; do
  root=$SP/d1222/main; [ "$tree" = proto ] && root=$SP/tk223/proto
  for s in 0 1; do
    (timeout 1700 unshare -rn $SP/prodB/bin/python -I -B $SP/tk223/scripts/replay_all.py $root $SP/item6/zips $SP/tk223/out/all/$tree.$s.jsonl $s 2 > $SP/tk223/out/all/$tree.$s.log 2>&1 < /dev/null; echo "exit $?" >> $SP/tk223/out/all/$tree.$s.log) &
  done
done
wait; echo done > $SP/tk223/out/all/done.flag
