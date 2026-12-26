"""「球队身份要人看」清单按原因数；「新别名未获核准」那一类按赛事数，并和被挡的标签对一下。
用法 review_reasons.py <apif_identity_review.csv> <apif_rejected_rows.csv>"""
import csv, sys
from collections import Counter
KEY = "新别名未获核准"
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
print("要人看", len(rows), "行；列", list(rows[0])[:14])
rc = Counter()
for r in rows:
    rc[(r.get("reason") or r.get("status") or "")[:40]] += 1
for k, v in rc.most_common(14): print(" ", v, k)
hit = [r for r in rows if KEY in (r.get("reason") or "")]
lk = "league" if "league" in rows[0] else "competition"
print("这一类", len(hit), "按赛事", dict(Counter(r.get(lk, "") for r in hit).most_common()))
blocked = {r["reason"].split("：", 1)[1] for r in csv.DictReader(open(sys.argv[2], encoding="utf-8", newline="")) if KEY in r["reason"]}
idk = next((k for k in ("provider_team_id", "provider_id", "team_id", "key") if k in rows[0]), None)
print("编号那一列", idk)
if idk:
    labs = {"apif:%s:team:%s" % (r[lk], r[idk]) for r in hit}
    print("这一类的标签", len(labs), "；被挡过的 62 个里在这一类的", len(labs & blocked), "；这一类里没被挡过的", len(labs - blocked))
