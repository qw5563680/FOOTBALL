"""只读：每个训练边开球时的积分表那几格，外加赛程给出的轮次。"""
import json, sys, time
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
from zucai.predict.goal_pricing.replay import _read_session
db, cutoff, out = Path(sys.argv[1]), utc(sys.argv[2]), sys.argv[3]
t = time.time()
corpus = history.load_corpus(db, with_absences=False)
rows = corpus._known_results(cutoff)
with Session(_read_session(db)) as s: rounds = read_schedule_rounds(s)
zones = read_league_zones()
sched = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
labels = sched.rounds
tables = LeagueTables(rows, zones, labels)
got = {f"{r['match_id']}|{side}": tables.context(r, side, r["kickoff_utc"]) for r in rows for side in ("home", "away")}
json.dump(dict(got=got, labels=labels), open(out, "w"), default=str)
print(len(got), "有积分表", sum(v is not None for v in got.values()), "轮次", len(labels), round(time.time() - t), "秒")
