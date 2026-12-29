"""把 refute.py 找出来的反例一场一场列出来。用法：refute_list.py <mini 目录> <仓库> <数据提交> <截点> <edges.py 的出口.json>"""
import collections, json, sys
sys.path.append(sys.argv[1])
import mini
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
engine = mini.build(sys.argv[2], sys.argv[3]); cutoff = utc(sys.argv[4])
with Session(engine) as session: corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session); names = dict(session.connection().exec_driver_sql("select id, name from teams").all())
schedule = ks.MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
byid = {r["match_id"]: r for r in corpus._known_results(cutoff)}
edges = json.load(open(sys.argv[5], encoding="utf-8"))["edges"]; begun, games = {}, collections.defaultdict(list)
for f in schedule._fixtures:
    kind = schedule.kind(f.league)
    if kind not in ("cup", "uefa") or f.cancelled: continue
    e = schedule.cup_edition(f); key = f.league, e; begun[key] = min(begun.get(key, f.kickoff), f.kickoff)
    for team, side in zip(f.sides, ("主", "客")): games[team, kind].append((f.kickoff, f.league, e, f.round_name, names[f.sides[1] if side == "主" else f.sides[0]]))
for v in games.values(): v.sort(key=lambda x: x[0])
for slot, kind in ((1, "cup"), (0, "uefa")):
    for key, state in edges.items():
        if state[slot] != 0: continue
        mid, side = key.rsplit("|", 1); row = byid[mid]; at = row["kickoff_utc"]; team = row[side + "_id"]
        later = [g for g in games.get((team, kind), ()) if g[0] > at and begun[g[1], g[2]] < at and g[0] - at < pd.Timedelta(days=330)]
        if later:
            print(kind, str(at)[:10], row["league"], names[team], "写出局；后来", [(str(g[0])[:10], g[1], g[2], g[3], g[4]) for g in later[:2]])
            print("      之前", [(str(g[0])[:10], g[1], g[2], g[3], g[4]) for g in games[team, kind] if at - pd.Timedelta(days=200) < g[0] < at][-3:])
