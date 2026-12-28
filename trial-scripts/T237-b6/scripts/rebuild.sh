#!/bin/bash
# 队名大单整套重出一遍（断网）。用法：rebuild.sh <SP>；每一步的输出留在 $N/total/rebuild.log
SP=$1; N=$SP/names6; D=$N/drafts; R=/home/user/FOOTBALL; P="timeout 115 unshare -rn $SP/prodB/bin/python -B"; C=c658f2f9046987afa2c62331ba1436976c3fd002; export PYTHONPATH=$R/src; set -e
X=$D/c20/exclusions_new.json,$D/c20/exclusion_toku_v2.json,$D/c20/exclusions_names.json,$D/c20/exclusions_spare.json; cd $N
python3 -I scripts/add_rest.py total/names311.json sfc/hist_2004.json total/hist_rest.json d2 sfc/all total/names_all.json sfc/hist_2004b.json | tail -1
python3 -I scripts/wiki_proof.py wiki3 sfc/all total/wiki_proof.json | grep -c 对上; python3 -I scripts/wiki_cross.py wiki3 sfc/all total/wiki_proof.json | tail -1
cd $R; $P $N/scripts/mk_official.py $N/total/names_all.json $N/sfc/hist_2004b.json $N/total/jc_ids742.json $SP/parlay/jcres.json $N/d2 data/league_map.json $N/venues.jsonl $C $D/official $N/total/wiki_proof.json $X < /dev/null
cd $N; python3 -I scripts/mk_final.py drafts $R d2 drafts/final; python3 -I scripts/mk_hist2.py sfc/hist_2004b.json d2 drafts $R drafts/final/3_sfc_history.json drafts/final/3_sfc_history_list.md
cd $R; $P $SP/item3d/scripts/validate_107.py data/team_aliases/api_football.json $D/u7/entr*.json $D/u4/entr*.json $D/c20/entr*.json $D/c45/entr*.json $D/c43/entr*.json $D/c6/entr*.json $D/t256/entr*.json $D/c118/entr*.json $D/br27/entr*.json $D/official/entr*.json $D/extra2/entr*.json $D/extra3/entr*.json < /dev/null
cd $N/x554; PYTHONPATH=$N/x554/src $P $N/scripts/chk_first.py $D/official/first_teams_official.json $D/official/first_teams_497.json $D/c118/first_teams_c118.json $D/br27/first_teams_br27.json < /dev/null
cd $R; $P $N/scripts/chk_nations.py $D/official/nations_official.json $N/d2 < /dev/null
$P $N/scripts/after_install.py $D $N/d2 $R $N/total/after_install.json < /dev/null
$P $N/scripts/jc_after.py $N/total/jc_ids742.json $SP/parlay/jcres.json $N/d2 $R $D < /dev/null
cd $N; python3 -I scripts/left_prov.py d2 $R/data/team_aliases/api_football.json drafts $R/data/league_map.json venues.jsonl total/left_leagues.md
python3 -I scripts/mk_total3.py drafts d2 $R total/after_install.json total/total_v3.md
sha256sum drafts/final/* | awk '{print substr($1,1,20),$2}'; echo 全部走完
