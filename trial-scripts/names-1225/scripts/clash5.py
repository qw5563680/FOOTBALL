"""第 3 件撞车 5 组：把清单里「最近的一对」两场的库里记录、同一天同赛事踢了几场、两队编号都打出来。只读。
用法：clash5.py <认队清单 csv> <matches.jsonl> <teams.jsonl> <out.json>"""
import collections
import csv
import json
import sys

revp, mp, tp, outp = sys.argv[1:5]
T = {}
for line in open(tp, encoding="utf-8"):
    r = json.loads(line)
    T[r[0]] = r[1]
M = {}
day = collections.Counter()
for line in open(mp, encoding="utf-8"):
    r = json.loads(line)
    M[r[0]] = r
    if r[1] == "apif":
        day[(r[2], r[5][:10])] += 1
out = {}
for r in csv.DictReader(open(revp, encoding="utf-8", newline="")):
    if r["section"] != "collision":
        continue
    ids = json.loads(r["closest_matches"])
    rows = []
    for i in ids:
        m = M[i]
        rows.append(dict(match_id=m[0], league=m[2], kickoff_utc=m[5], home=T[m[3]], away=T[m[4]], status=m[7], same_day_same_league=day[(m[2], m[5][:10])]))
    out[r["league"] + "/" + r["provider_team_id"]] = dict(hours=float(r["closest_hours"]), canonical=r["canonical"], count=int(r["count"]), pair=rows)
    print(r["league"], r["provider_team_id"], r["canonical"], round(float(r["closest_hours"]), 2), "小时")
    for x in rows:
        print("    ", x["match_id"], x["league"], x["kickoff_utc"][:16], x["home"], "-", x["away"], x["status"], "同日同赛事", x["same_day_same_league"], "场")
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for lg, days in (("英甲", ["2011-12-30", "2011-12-31", "2012-01-02", "2015-12-26", "2015-12-28", "2013-04-27", "2013-05-03", "2013-05-04", "2013-05-06", "2013-05-19"]),):
    print(lg, {d: day[(lg, d)] for d in days})
print("英甲 2013-05-03 到 05-19", sum(v for (l, d), v in day.items() if l == "英甲" and "2013-05-03" <= d <= "2013-05-19"), "场；2013-04-28 到 05-02", sum(v for (l, d), v in day.items() if l == "英甲" and "2013-04-28" <= d <= "2013-05-02"))
print("日天皇杯 2022-05-21、22", day[("日天皇杯", "2022-05-21")], day[("日天皇杯", "2022-05-22")], "；2022-06-01", day[("日天皇杯", "2022-06-01")])
