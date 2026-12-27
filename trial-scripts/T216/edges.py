"""Read-only: count next-match edges that point at another copy of the same match."""
import json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
from zucai.models import Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.replay import _read_session

db, cutoff, out = Path(sys.argv[1]), utc(sys.argv[2]), sys.argv[3]
t = time.time()
corpus = history.load_corpus(db, with_absences=False)
rows = corpus._known_results(cutoff)
engine = _read_session(db)
with Session(engine) as s:
    rounds = read_schedule_rounds(s)
    names = dict(s.execute(select(Team.id, Team.name)).all())
zones = read_league_zones()
schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
print("读好", len(rows), "训练行", len(corpus._fixtures), "场", round(time.time() - t), "秒", flush=True)
edges = {}
for row in rows:
    for side in ("home", "away"):
        got = schedule.next_match(row, side, row["kickoff_utc"])
        edges[f"{row['match_id']}|{side}"] = got and [got["match_id"], got["kickoff_utc"], got["proof"]]
json.dump(dict(edges=edges, members={r["match_id"]: list(r.get("member_ids") or [r["match_id"]]) for r in rows}), open(out, "w"))
print("边", len(edges), "有下一场", sum(v is not None for v in edges.values()), round(time.time() - t), "秒")
