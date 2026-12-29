"""「出局 → 不知道」的，逐类看：后来在当时已经开踢的那一届里踢了没有。用法：early.py <mini 目录> <仓库> <数据提交> <截点> <改前.json> <改后.json>"""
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
with Session(engine) as session: corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session)
schedule = ks.MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True); byid = {r["match_id"]: r for r in corpus._known_results(cutoff)}
a, b = (json.load(open(p, encoding="utf-8"))["edges"] for p in sys.argv[5:7]); begun, games = {}, collections.defaultdict(list)
for f in schedule._fixtures:
    if schedule.kind(f.league) != "cup" or f.cancelled: continue
    e = schedule.cup_edition(f); begun[f.league, e] = min(begun.get((f.league, e), f.kickoff), f.kickoff)
    for team in f.sides: games[team].append((f.kickoff, f.league, e))
tally = collections.Counter(); teams = collections.defaultdict(set)
for k in a:
    if (a[k][1], b[k][1]) != (0, None): continue
    mid, side = k.rsplit("|", 1); at = byid[mid]["kickoff_utc"]; team = byid[mid][side + "_id"]
    later = [g for g in sorted(games[team]) if g[0] > at and begun[g[1], g[2]] < at and g[0] - at < pd.Timedelta(days=330)]
    key = (later[0][1] if later else "后来没踢", a[k][3]); tally[key] += 1; teams[key].add((a[k][5], a[k][4][:4]))
for key, n in tally.most_common(): print(key, n, "支·季", len(teams[key]), sorted(teams[key])[:4])
