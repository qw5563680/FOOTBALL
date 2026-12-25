# 其余四样（球队统计、事件、首发、球员）：探测结果和目录标志对不对得上（按赛事赛季）
import csv, json, sys
from collections import Counter, defaultdict
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
cov = json.load(open(sys.argv[2], encoding="utf-8"))["leagues"]
c = defaultdict(Counter)
for r in rows:
    ep = r["endpoint"].split("?")[0]
    f = cov.get(r["league"], {}).get(r["season"], {})
    key = {"fixtures/statistics":"statistics_fixtures","fixtures/events":"events","fixtures/lineups":"lineups","fixtures/players":"statistics_players","injuries":"injuries"}.get(ep)
    if not key: continue
    flag = f.get(ep, f.get(key))
    c[ep][(flag, "有" if int(r["results"] or 0) else r["outcome"])] += 1
for k, v in c.items(): print(k, dict(v))
print(list(cov["39"]["2026"].items()))
