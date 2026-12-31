"""手写名单那一节在真库上的结果；再把每一条补进去的比赛主客对调，看拦不拦得住。只读。hands.py <库> <截点 UTC> <出口>"""
import json, sys, time
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import history, manual_lists, t164_context
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.base import utc
db, cutoff, out = Path(sys.argv[1]), utc(sys.argv[2]), sys.argv[3]
t = time.time()
corpus = history.load_corpus(db, with_absences=False, date_late=True)
venues, zones = NeutralVenues.read(), read_league_zones()
engine = _read_session(db)
with Session(engine) as s: rounds = read_schedule_rounds(s)
engine.dispose()
rows = t164_context.full_history(corpus, cutoff, neutral_venues=venues)
schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
official = corpus.official_results(cutoff, rows)
def look(z):
    census = manual_lists.TableCensus(official, z, schedule.rounds, cutoff=cutoff)
    return manual_lists.inspect_hand_lists(rows, [], z, schedule.rounds, venues, cutoff, census=census)
doc = look(zones)
Path(out).write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True, default=str), encoding="utf-8")
print("条数", Counter(r["outcome"] for r in doc["adjustments"]), "要处理", doc["problem_counts"], flush=True)
added = [r for r in doc["adjustments"] if r["outcome"].startswith("added")]
print("补进去的", [(r["league"], r["season"], r.get("home"), r.get("away")) for r in added], flush=True)
swapped, n = dict(zones), 0
for key, zone in zones.items():
    new = []
    for a in zone.adjustments:
        hit = [r for r in added if (r["league"], r["season"]) == key and r.get("home") == getattr(a, "home", None) and r.get("away") == getattr(a, "away", None)]
        if hit:
            new.append(replace(a, home=a.away, away=a.home, home_goals=a.away_goals, away_goals=a.home_goals)); n += 1
        else: new.append(a)
    if tuple(new) != tuple(zone.adjustments): swapped[key] = replace(zone, adjustments=tuple(new))
doc = look(swapped)
print("把这", n, "条的主客对调", Counter(r["outcome"] for r in doc["adjustments"]), "要处理", doc["problem_counts"], "用时", round(time.time() - t), flush=True)
