"""把日程切到截点再读一遍（大考的独立复算就是这么切的），杯赛进度、下一场要一样。用法：cut.py <mini 目录> <仓库> <数据提交> <周一,…>"""
import collections, sys, time
sys.path.append(sys.argv[1])
import mini, pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
engine = mini.build(sys.argv[2], sys.argv[3])
with Session(engine) as session: corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session)
zones = read_league_zones(); full = ks.MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
last = corpus._known_results(utc("2026-12-28T22:30Z")); n = bad = 0; states = collections.Counter()
for day in sys.argv[4].split(","):
    at = utc(day + "T00:00Z"); known = [r for r in last if r["available_utc"] is not None and utc(r["available_utc"]) < at]
    a, b = ks.CupResultHistory(known, full), ks.CupResultHistory(known, full.truncated(at)); cut = b.schedule
    for row in last:
        if not at <= row["kickoff_utc"] < at + pd.Timedelta(days=7): continue
        for side in ("home", "away"):
            x, y = a.context(row, side, at), b.context(row, side, at); n += 1; states[tuple(x.values())] += 1
            if x != y or full.next_match(row, side, at) != cut.next_match(row, side, at): bad += 1; print("不一样", day, row["match_id"], side, x, y)
print("比了", n, "条，不一样", bad, dict(states))
