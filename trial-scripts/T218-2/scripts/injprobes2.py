# 目录标志和探测结果一不一致；每次探测的日期
import csv, json, sys
from collections import Counter
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8")) if "injur" in r["endpoint"]]
cov = json.load(open(sys.argv[2], encoding="utf-8"))["leagues"]
c = Counter()
for r in rows:
    flag = cov.get(r["league"], {}).get(r["season"], {}).get("injuries")
    c[(flag, r["outcome"], "有" if int(r["results"] or 0) else "空")] += 1
    if (flag is True) != (int(r["results"] or 0) > 0): print("不一致", r["league"], r["season"], flag, r["outcome"], r["results"], r["observed_utc"], r["reason"][:80])
print(c)
runs = {}
for r in rows: runs.setdefault(r["run_id"], r["observed_utc"][:10])
print(Counter(runs.values()))
