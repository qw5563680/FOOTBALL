#!/bin/bash
# usage: run_wf.sh <dbindex> <league> [<league> ...]
W=/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/wfrun
idx=$1; shift
cd $W
for lg in "$@"; do
  src=$(python3 -I -c "import json,sys; print(','.join(json.load(open('/home/user/FOOTBALL/data/model/params.json'))['leagues'][sys.argv[1]]['sources']))" "$lg")
  start=$(date +%s)
  PYTHONPATH=/home/user/FOOTBALL/src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m zucai.cli train --league "$lg" --source "$src" --since 2024-07-01 --as-of 2026-12-01 --db $W/db$idx.db --params-file /home/user/FOOTBALL/data/model/params.json --output $W/$lg.pkl --predictions-out $W/$lg.jsonl > $W/$lg.summary.json 2> $W/$lg.err
  echo "$lg rc=$? $(( $(date +%s)-start ))s" >> $W/progress.log
done
