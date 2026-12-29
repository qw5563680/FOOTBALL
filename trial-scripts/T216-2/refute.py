"""找反例：写「出局」的队次里，后来还在「当时已经开踢的那一届」踢了球的（审查窗口 2026-12-29 11:46 的找法）。只读、断网。
用法：refute.py <mini.py 所在目录> <仓库> <数据提交> <截点> <edges.py 的输出.json>    （PYTHONPATH＝改了以后的树）"""
import bisect, collections, json, sys
sys.path.append(sys.argv[1])
import mini
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
engine = mini.build(sys.argv[2], sys.argv[3]); cutoff = utc(sys.argv[4])
with Session(engine) as session: corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session)
schedule = ks.MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
rows = corpus._known_results(cutoff); byid = {r["match_id"]: r for r in rows}
edges = json.load(open(sys.argv[5], encoding="utf-8"))["edges"]
begun, games = {}, collections.defaultdict(list)
for f in schedule._fixtures:
    kind = schedule.kind(f.league)
    if kind not in ("cup", "uefa") or f.cancelled: continue
    e = schedule.cup_edition(f); key = f.league, e
    begun[key] = min(begun.get(key, f.kickoff), f.kickoff)
    for team in f.sides: games[team, kind].append((f.kickoff, f.league, e))
for v in games.values(): v.sort()
for slot, kind in ((1, "cup"), (0, "uefa")):
    out, bad, who = 0, collections.Counter(), collections.Counter()
    for key, state in edges.items():
        if state[slot] != 0: continue
        out += 1; mid, side = key.rsplit("|", 1); row = byid[mid]; at = row["kickoff_utc"]; team = row[side + "_id"]; season = {}
        for kickoff, league, e in games.get((team, kind), ()):
            if kickoff > at and begun[league, e] < at and kickoff - at < pd.Timedelta(days=330):
                bad[league] += 1; who[row["league"], str(at)[:4]] += 1; break
    print(kind, "写出局的", out, "后来还踢了", sum(bad.values()), dict(bad)); print("   ", who.most_common(12))
