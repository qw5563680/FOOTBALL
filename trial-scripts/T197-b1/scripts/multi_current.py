"""接口赛事目录原件里：哪些赛事同时有不止一个「当季」年份；一共多少赛事。只读。用法 multi_current.py <apif-raw.json>"""
import json, sys, collections
doc = json.load(open(sys.argv[1], encoding="utf-8"))
rows = doc["response"]
print("赛事数", len(rows))
n = collections.Counter()
for r in rows:
    cur = [s for s in r["seasons"] if s.get("current") is True]
    years = sorted({s["year"] for s in cur})
    n[len(years)] += 1
    if len(years) > 1:
        lg = r["league"]; c = r.get("country", {})
        print("多个当季：编号", lg["id"], "|", lg["name"], "|", c.get("name"), "|", lg.get("type"))
        for s in cur: print("   年份", s["year"], "从", s.get("start"), "到", s.get("end"))
print("当季年份个数 → 赛事数", dict(sorted(n.items())))
