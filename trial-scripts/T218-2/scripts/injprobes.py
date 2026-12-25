# 探测记录里伤停那几行：每个赛事、赛季问过几次、来源给没给
# 用法：injprobes.py <apif_stats_probes.csv> <season_coverage.json> <league_map.json>
import csv, json, sys
from collections import defaultdict
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
cov = json.load(open(sys.argv[2], encoding="utf-8")); reg = json.load(open(sys.argv[3], encoding="utf-8"))["providers"]["apif"]
print("列", list(rows[0]))
g = defaultdict(list)
for r in rows:
    if "injur" in (r.get("endpoint") or ""):
        g[(int(r.get("league_id") or r.get("league") or 0), str(r.get("season")))].append(r)
print("伤停探测行", sum(map(len, g.values())))
for k in sorted(g):
    flags = cov["leagues"].get(str(k[0]), {}).get(k[1], {}).get("injuries")
    v = g[k]
    print(k, reg.get(str(k[0]), {}).get("config", {}).get("league"), "目录标志", flags, [(r.get("run_id"), r.get("status") or r.get("outcome"), r.get("result_count") or r.get("results") or r.get("rows")) for r in v][:4])
