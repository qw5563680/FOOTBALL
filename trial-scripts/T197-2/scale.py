"""两批进来以后：每周问的球队页多多少、每天刷新多少季。只读。用法：python3 -I scale.py batch_season.json teams.json league_map.json refresh_now.csv"""
import json, sys, csv, datetime as dt, collections
b = json.load(open(sys.argv[1], encoding="utf-8")); teams = json.load(open(sys.argv[2], encoding="utf-8")); reg = json.load(open(sys.argv[3], encoding="utf-8"))["providers"]["apif"]
new = {str(r["code"]): r for r in b}; one = next(iter(teams.items())); print("样子", one[0], json.dumps(one[1], ensure_ascii=False)[:300])
def comps(v): return {str(x["league_id"]) for x in v}
hit = {t: comps(v) for t, v in teams.items()}
inn = {t for t, c in hit.items() if c & set(new)}; print("两批里的球队", len(inn))
for k in (1, 2):
    for kind in ("联赛", "杯赛"):
        S = {c for c, r in new.items() if r["batch"] == k and r["kind"] == kind}; print(k, kind, len(S), "赛事", len({t for t, c in hit.items() if c & S}), "队")
today = dt.date(2026, 12, 28); D = dt.date.fromisoformat; act = []
for c, r in new.items():
    s = max(r["seasons"], key=lambda s: s["year"]); st, en = D(s["start"]), D(s["end"])
    act.append("还早" if st > today + dt.timedelta(30) else "过期" if today > en + dt.timedelta(120) else "每天刷")
print("最新一季", collections.Counter(act)); rows = list(csv.DictReader(open(sys.argv[4], encoding="utf-8"))); print("现在一天刷", sum(r["day"] == "2026-12-28" for r in rows))
