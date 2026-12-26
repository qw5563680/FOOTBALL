"""目录原件里同一个赛事同一年有不止一条的。用法 dup_years.py <apif-raw.json>"""
import json, sys
from collections import Counter
rows = json.load(open(sys.argv[1], encoding="utf-8"))["response"]
n = 0
for r in rows:
    c = Counter(s["year"] for s in r["seasons"])
    for y, k in sorted(c.items()):
        if k > 1:
            n += 1
            print(r["league"]["id"], r["league"]["name"], r["country"]["name"], y, [(s.get("start"), s.get("end"), s.get("current")) for s in r["seasons"] if s["year"] == y])
print("同一年不止一条的", n)
