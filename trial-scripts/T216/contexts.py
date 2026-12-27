"""Read-only: cup progress of every training side at its own kickoff."""
import json, sys, time
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.replay import _read_session
db, cutoff, out = Path(sys.argv[1]), utc(sys.argv[2]), sys.argv[3]
t = time.time()
corpus = history.load_corpus(db, with_absences=False)
rows = corpus._known_results(cutoff)
with Session(_read_session(db)) as s: rounds = read_schedule_rounds(s)
schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
cups = CupResultHistory(rows, schedule)
got = {f"{r['match_id']}|{side}": cups.context(r, side, r["kickoff_utc"]) for r in rows for side in ("home", "away")}
json.dump(got, open(out, "w")); print(len(got), round(time.time() - t), "秒")
