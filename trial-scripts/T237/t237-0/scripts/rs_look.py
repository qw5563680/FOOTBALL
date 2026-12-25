"""看 apif_round_sources.csv 的表头，和给定几场接口比赛号在 observations 里写的轮次。只读。用法 rs_look.py <csv> <比赛号…>"""
import csv, json, sys
from collections import defaultdict
csv.field_size_limit(10**9)
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
print(len(rows), "行；列：", list(rows[0].keys()))
want = set(sys.argv[2:]); got = defaultdict(lambda: defaultdict(int))
for r in rows:
    try: obs = json.loads(r.get("observations") or "[]")
    except Exception: continue
    for o in obs:
        if isinstance(o, list) and len(o) >= 2 and str(o[0]) in want: got[str(o[0])][o[1]] += 1
for w in sorted(want): print(w, dict(got.get(w, {})))
print("第一行（截短）：", {k: v[:60] for k, v in rows[0].items()})
