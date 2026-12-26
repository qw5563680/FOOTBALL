"""官方积分榜对程序自己的表：比赛行用新模型那一套读法（load_corpus → full_history → LeagueTables）。只读、断网。
用法：PYTHONPATH=<程序树>/src python standings_own.py <库> <state/audit/standings_probe.json>"""
import collections, json, resource, sys, time
from datetime import UTC, datetime
from sqlalchemy.orm import Session
from zucai.db import get_engine
from zucai.predict.goal_pricing import history, league_standings as L, t164_context
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

start = time.time()


def lap(name):
    global start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2
    print(f"{name}：{time.time() - start:.1f} 秒，到此峰值 {peak:.2f} GB", flush=True)
    start = time.time()


base, probe, cutoff = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), datetime.now(UTC)
corpus = history.load_corpus(base, with_absences=False)
lap("读库")
engine = get_engine(base)
with Session(engine) as session:
    rounds = read_schedule_rounds(session)
zones = L.read_league_zones()
rows = t164_context.full_history(corpus, cutoff, neutral_venues=NeutralVenues.read())
schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
lap(f"整理比赛行 {len(rows)}")
tables = L.LeagueTables(rows, zones, schedule.rounds)
lap("建表")
count = collections.Counter()
for season in probe["seasons"]:
    key, best = (season["league"], season["season"]), {}
    for row in (row for table in season["tables"] for row in table["teams"]):
        if row["team_id"] not in best or row["played"] > best[row["team_id"]]["played"]:
            best[row["team_id"]] = row
    states = tables._checkpoints.get(key, ((), (None,)))[1]
    if not states[-1]:
        count["咱们的表停了"] += 1
        print("咱们的表停了", key)
        continue
    ours = collections.Counter((c.played, c.scored, c.conceded, c.points) for c in states[-1])
    theirs = collections.Counter((r["played"], r["goals_for"], r["goals_against"], r["points"]) for r in best.values())
    a, b = sorted((ours - theirs).elements()), sorted((theirs - ours).elements())
    kind = "一样" if not a and not b else "只差积分" if sorted(x[:3] for x in a) == sorted(x[:3] for x in b) else "进失球也差"
    count[kind] += 1
    if a or b:
        print(kind, key, "咱们", a[:9], "官方", b[:9])
lap("对数")
print(dict(count))
