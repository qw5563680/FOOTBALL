"""T225-1 第 3.1 条的参照脚本（逐行抵的写法）：官方积分榜对程序自己的表，178 季。只读、断网。
先拿咱们最后一张表一行一行抵；官方剩下的行，再拿咱们剩下的那几支队更早的行抵：范围是取表那一刻往前 7 天里的各张表，
加上窗口开始时正用着的那一张；一支队只用一次。
用法：PYTHONPATH=<程序树>/src python standings_rows.py <库> <standings_probe.json> <取表时刻> [只用这一刻以前知道的比分]"""
import collections, json, sys
from datetime import UTC, datetime, timedelta
import pandas as pd
from sqlalchemy.orm import Session
from zucai.db import get_engine
from zucai.predict.goal_pricing import history, league_standings as L, t164_context
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.seasons import season_bounds, season_for

base, probe, fetch = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), pd.Timestamp(sys.argv[3])
corpus = history.load_corpus(base, with_absences=False)
with Session(get_engine(base)) as session:
    rounds = read_schedule_rounds(session)
zones = L.read_league_zones()
rows = t164_context.full_history(corpus, datetime.now(UTC), neutral_venues=NeutralVenues.read())
names = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True).rounds  # 每取一次都重建，只取一次
if len(sys.argv) > 4:
    rows = [r for r in rows if r.get("available_utc") is not None and pd.Timestamp(r["available_utc"]) <= pd.Timestamp(sys.argv[4])]
tables = L.LeagueTables(rows, zones, names)
ours_row = lambda c: (c.played, c.points, c.scored, c.conceded)
their_row = lambda r: (r["played"], r["points"], r["goals_for"], r["goals_against"])


def judge(season):
    key, best = (season["league"], season["season"]), {}
    for r in (r for table in season["tables"] for r in table["teams"]):
        if r["team_id"] not in best or r["played"] > best[r["team_id"]]["played"]:
            best[r["team_id"]] = r
    low, high = (pd.Timestamp(x) for x in season_bounds(key[1], key[0]))
    if len(best) != zones[key].teams or any(not low <= pd.Timestamp(r["update"]) < high for r in best.values()):
        return "官方表不是这一季的", len(best)
    stamps, states = tables._checkpoints.get(key, ([], [None]))
    if not states[-1]:
        return "咱们的表停了", ""
    edge, pairs = fetch - timedelta(days=7), [(t, s) for (t, _), s in zip(stamps, states) if s]
    window = [s for t, s in pairs if t < edge][-1:] + [s for t, s in pairs if t >= edge]
    ours, left = {c.team: ours_row(c) for c in states[-1]}, list(best.values())
    for team, mine in list(ours.items()):
        if hit := next((r for r in left if their_row(r) == mine), None):
            left.remove(hit)
            ours.pop(team)
    older = {t: {ours_row(c) for s in window for c in s if c.team == t} for t in ours}
    used = {}

    def fit(i, seen):
        for t in ours:
            if t not in seen and their_row(left[i]) in older[t]:
                seen.add(t)
                if t not in used or fit(used[t], seen):
                    used[t] = i
                    return True
        return False

    left = [r for i, r in enumerate(left) if not fit(i, set())]
    rest = [v for t, v in ours.items() if t not in used]
    if not left:
        return "一样", ""
    names_left = [f"{r['name']}（{r['team_id']}）" for r in left]
    if sorted((r["played"], r["goals_for"], r["goals_against"]) for r in left) == sorted((v[0], v[2], v[3]) for v in rest):
        return "只差积分", names_left
    more = (sum(r["played"] for r in best.values()) - sum(c.played for c in states[-1])) / 2
    return ("官方多", [more, names_left]) if more > 0 else ("进失球也差", names_left)


found = collections.defaultdict(list)
for season in probe["seasons"]:
    kind, note = judge(season)
    found[kind].append((season["league"], season["season"], note))
print({k: len(v) for k, v in found.items()})
for kind, items in found.items():
    if kind != "一样":
        now = [x for x in items if x[1] == season_for(fetch.to_pydatetime(), x[0])]
        print(kind, "｜现在这一季", now, "｜往季", [x for x in items if x not in now])
