"""配置里的摆法（league_zones.json 的 format）对官方给了几张表；现在这一季（season_for(探路那天)）各联赛官方表的更新日子和场次。
用主干自己的 read_league_zones、season_for。只读、断网。
用法 PYTHONPATH=<主干>/src python zone_vs_tables.py <standings_probe.json> <探路那天 YYYY-MM-DD>"""
import json, sys
from collections import Counter
import pandas as pd
from zucai.predict.goal_pricing import league_standings as L
from zucai.predict.seasons import season_for
zones = L.read_league_zones(); d = json.load(open(sys.argv[1], encoding="utf-8")); day = pd.Timestamp(sys.argv[2], tz="UTC")
c = Counter((str(zones[s["league"], s["season"]].format), len(s["tables"])) for s in d["seasons"])
print("摆法 × 表数", sorted(c.items()))
for s in d["seasons"]:
    z = zones[s["league"], s["season"]]
    if (z.format == "split") != (len(s["tables"]) == 3) or (z.format == "conferences") != (len(s["tables"]) == 2):
        print("  摆法和表数不是一对一", s["league"], s["season"], z.format, len(s["tables"]), [t["group"][:30] for t in s["tables"]])
cur = {}
for lg in sorted({k[0] for k in zones}):
    lab = season_for(day, lg)
    cur[lg] = lab if (lg, lab) in zones else None
print("现在这一季在配置里的联赛", sum(v is not None for v in cur.values()), "不在的", [k for k, v in cur.items() if v is None])
ups = Counter()
for s in d["seasons"]:
    if cur.get(s["league"]) != s["season"]: continue
    best = {}
    for t in s["tables"]:
        for r in t["teams"]:
            if r["team_id"] not in best or r["played"] > best[r["team_id"]]["played"]: best[r["team_id"]] = r
    u = sorted({r["update"][:10] for r in best.values()}); p = sorted(r["played"] for r in best.values())
    ups[u[-1]] += 1
    print("  ", s["league"], s["season"], "更新", u[0] if len(u) > 1 else "", u[-1], "场次", p[0], "–", p[-1], "表", len(s["tables"]))
print("最新更新日子分布", sorted(ups.items()))
