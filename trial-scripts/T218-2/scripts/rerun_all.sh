#!/bin/sh
# 把写单要用的数重量一遍，每样的输出各存一个文件（断网、只读；目录是造的那几样写明了）。
SP="${SP:?先把 SP 设成自己机器上的工作目录}"
T=$SP/tk2182; O=$T/out/rerun; S=$T/scripts
PY=$SP/prodB/bin/python; M=$SP/d1222/main; P=$T/pt; A=$SP/d1222/arc
DB=$SP/d1222/db/feeds.db; INJ=$SP/t2102/inj_shards
mkdir -p $O $T/tmp/rr/gate_m $T/tmp/rr/gate_p $T/tmp/rr/real
run() { name=$1; shift; ( cd /tmp && timeout 110 unshare -rn $PY -I -B "$@" > $O/$name.txt 2>&1 < /dev/null; echo "exit=$?" >> $O/$name.txt ); }
date -u > $O/_start.txt
run who_main  $S/who_uses_table.py $M &
run next_main $S/next_season.py $M &
run path_main $S/new_season_path.py $M &
run daily_main $S/daily_inj.py $M &
wait
run daily_pt  $S/daily_inj.py $P &
run ucl_main  $S/ucl_feb.py $M &
run ucl_pt    $S/ucl_feb.py $P &
run model_main $S/model_scope.py $M $DB $INJ &
wait
run model_pt  $S/model_scope.py $P $DB $INJ &
run gate_main $S/gate_windows.py $M $A $T/out/synth.json $T/tmp/rr/gate_m &
run gate_pt   $S/gate_windows.py $P $A $T/out/synth.json $T/tmp/rr/gate_p &
run store     $S/store_real.py $P $A $T/out/synth.json $T/tmp/rr/real &
wait
date -u > $O/_end.txt
