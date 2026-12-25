#!/bin/sh
# 第二批重量：小试 11 组、存档检查演示（主干／试改版）、主干读试改版存的存档、整条命令的小测试。断网；目录是造的。
SP="${SP:?先把 SP 设成自己机器上的工作目录}"
T=$SP/tk2182; O=$T/out/rerun; S=$T/scripts
PY=$SP/prodB/bin/python; M=$SP/d1222/main; P=$T/pt; A=$SP/d1222/arc
DB=$SP/d1222/db/feeds.db; INJ=$SP/t2102/inj_shards
mkdir -p $O $T/tmp/rr/u $T/tmp/rr/old $T/tmp/rr/hz $T/tmp/rr/e2e
run() { name=$1; shift; ( cd /tmp && TMPDIR=$T/tmp/rr/hz timeout 110 unshare -rn $PY -I -B "$@" > $O/$name.txt 2>&1 < /dev/null; echo "exit=$?" >> $O/$name.txt ); }
date -u > $O/_start2.txt
run unit $S/t2182_unit.py $P $A/state/catalogue/43562856462-1/apif-raw.json $T/out/synth.json $A $T/tmp/rr/u $T/out/synth_older.json $T/out/synth_bad.json &
run hazard_main $S/hazard_inj.py $M $DB $INJ 俄超 235 2026 2026-09-01 &
run hazard_pt   $S/hazard_inj.py $P $DB $INJ 俄超 235 2026 2026-09-01 &
run oldprog_main $S/oldprog_dir.py $M $T/tmp/keep/archive $T/tmp/rr/old &
wait
( cd $P && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$P/src timeout 110 unshare -rn $PY -m pytest -q -p no:cacheprovider --basetemp=$T/tmp/rr/e2e/bt tests/test_t2182_try.py > $O/e2e_pt.txt 2>&1 < /dev/null; echo "exit=$?" >> $O/e2e_pt.txt )
date -u > $O/_end2.txt
