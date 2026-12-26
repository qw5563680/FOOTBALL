"""量「是不是这一季的表」那道关：官方表的队数、最多场次、更新日子，对程序自己的积分表配置（league_zones.json）和赛季起止。
用主干自己的 read_league_zones、season_bounds。只读、断网。
用法 PYTHONPATH=<主干>/src python gate_measure.py <standings_probe.json>"""
import json, sys
from collections import Counter
import pandas as pd
from zucai.predict.goal_pricing import league_standings as L
from zucai.predict.seasons import season_bounds
zones = L.read_league_zones(); d = json.load(open(sys.argv[1], encoding="utf-8"))
print("配置里的季", len(zones), "样本里的季", len(d["seasons"]), "两边都有", sum((s["league"], s["season"]) in zones for s in d["seasons"]))
c = Counter(); rows = []
for s in d["seasons"]:
    z = zones[s["league"], s["season"]]
    best = {}
    for t in s["tables"]:
        for r in t["teams"]:
            if r["team_id"] not in best or r["played"] > best[r["team_id"]]["played"]: best[r["team_id"]] = r
    n = len(best); top = max(r["played"] for r in best.values())
    cap = z.rounds if z.format != "split" else z.after + max(z.group_rounds)
    ups = sorted(pd.Timestamp(r["update"]) for r in best.values())
    low, high = season_bounds(s["season"], s["league"])
    flags = []
    if n != z.teams: flags.append(f"队数 {n}≠{z.teams}")
    if top > cap: flags.append(f"场次 {top}>{cap}")
    if ups[0] < low: flags.append(f"更新早于季初 {ups[0].date()}<{low.date()}")
    late = (ups[-1] - high).days
    if late > 0: flags.append(f"更新晚于季末 {late} 天（{ups[-1].date()}，季末 {high.date()}）")
    c["有记号" if flags else "没记号"] += 1
    c[f"格式 {z.format}"] += 1
    if flags: rows.append((s["league"], s["season"], z.format, flags))
    if top < cap: c["没踢满"] += 1
print(dict(c))
for r in rows: print("  ", r)
