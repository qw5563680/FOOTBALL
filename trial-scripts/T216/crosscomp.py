"""只读：同主客、一天以内、写在两个赛事名下的行；和因为同一时刻两场而空的训练边。"""
import json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds, _EIGHT_DAYS
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.replay import _read_session
from bisect import bisect_right
db, cutoff = Path(sys.argv[1]), utc(sys.argv[2])
corpus = history.load_corpus(db, with_absences=False)
rows = corpus._known_results(cutoff)
with Session(_read_session(db)) as s: rounds = read_schedule_rounds(s)
sched = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
F = corpus._fixtures
pairs = defaultdict(list)
for k, r in F.items(): pairs[r["home_id"], r["away_id"]].append((utc(r["kickoff_utc"]), k, r["league"]))
import pandas as pd
day = pd.Timedelta(days=1); found = []
for v in pairs.values():
    v.sort()
    for i, a in enumerate(v):
        for b in v[i + 1:]:
            if b[0] - a[0] > day: break
            if sched.competition(a[2]) != sched.competition(b[2]): found.append((a, b))
print("两个赛事名下的对", len(found), Counter((a[2], b[2], a[1].split(":")[0], b[1].split(":")[0], str(b[0] - a[0])) for a, b in found).most_common(30))
for a, b in found:
    fa, fb = sched._row_fixture(a[1]), sched._row_fixture(b[1])
    print(a[0].isoformat()[:16], a[1], a[2], rounds.get(a[1]), fa.proof, "|", b[1], b[2], rounds.get(b[1]), fb.proof, F[a[1]].get("status"), F[b[1]].get("status"))
# 同一时刻两场而空
c = Counter(); ex = []
for r in rows:
    kick = utc(r["kickoff_utc"]); at = sched.clock(r, kick) if hasattr(sched, "clock") else kick
    for side in ("home", "away"):
        if sched.next_match(r, side, kick) is not None: continue
        stamps, fx = sched._teams.get(r[f"{side}_id"], ((), ()))
        lo, hi = bisect_right(stamps, kick), bisect_right(stamps, kick + _EIGHT_DAYS)
        proven = [f for f in fx[lo:hi] if sched._proof(f, at)]
        if len(proven) > 1 and proven[0].kickoff == proven[1].kickoff:
            c[proven[0].league, proven[1].league] += 1
            ex.append((r["match_id"], side, *[(f.match_id, f.league, f.home, f.away, f.round_name, str(f.kickoff)[:16]) for f in proven[:2]]))
print("同一时刻两场而空", sum(c.values()), c)
for e in ex[:30]: print(*e)
