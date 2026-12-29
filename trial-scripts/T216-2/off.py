"""每天那一趟里，「下一场」指到已经知道延期的比赛的有几个。用法：off.py <mini 目录> <仓库> <数据提交> <截点> <看几天>"""
import sys
sys.path.append(sys.argv[1])
import mini, pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.t164_context import DailySchedule
engine = mini.build(sys.argv[2], sys.argv[3]); at = utc(sys.argv[4]); end = at + pd.Timedelta(days=int(sys.argv[5]))
with Session(engine) as session:
    corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session); names = dict(session.connection().exec_driver_sql("select id, name from teams").all())
s = DailySchedule(corpus._fixtures, read_league_zones(), rounds, cutoff=at, full_profile=True); n = 0; hit = []
for key, row in corpus._fixtures.items():
    if row["status"] != "scheduled" or not at <= row["kickoff_utc"] < end: continue
    for side in ("home", "away"):
        found = s.next_match(row, side, at); n += 1
        if found and corpus._fixtures[found["match_id"]]["status"] == "cancelled": hit.append((str(row["kickoff_utc"])[:16], row["league"], names[row[f"{side}_id"]], found["match_id"], round(found["days"], 1)))
print("看了", n, "边，指到延期、取消的", len(hit)); [print("  ", h) for h in hit]
