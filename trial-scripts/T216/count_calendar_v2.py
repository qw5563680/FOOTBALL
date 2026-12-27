"""只读、断网：数新模型赛程里「下一场」指到哪里。用法：
python -B count_calendar.py 数 <库> <截点> <输出.json>
python -B count_calendar.py 比 <主干.json> <本PR.json>
"""

import hashlib
import json
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path


def digest(items):
    h = hashlib.sha256()
    for item in items:
        h.update(repr(item).encode())
    return h.hexdigest()[:16]


def count(database, cutoff, output):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from zucai.models import Match, Result
    from zucai.predict.base import utc
    from zucai.predict.goal_pricing import history
    from zucai.predict.goal_pricing import known_schedule as ks
    from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
    from zucai.predict.goal_pricing.replay import _read_session
    from zucai.predict.seasons import season_for

    corpus = history.load_corpus(Path(database), with_absences=False)
    rows = corpus._known_results(utc(cutoff))
    with Session(_read_session(Path(database))) as session:
        rounds = ks.read_schedule_rounds(session)
        status = dict(session.execute(select(Match.match_id, Match.status)).all())
        goals = select(Result.match_id, Result.home_goals, Result.away_goals)
        score = {key: (home, away) for key, home, away in session.execute(goals)}
    zones, fixtures = read_league_zones(), corpus._fixtures
    schedule = ks.MotivationSchedule(fixtures, zones, rounds, full_profile=True)
    tables = LeagueTables(rows, zones, schedule.rounds)
    cups = ks.CupResultHistory(rows, schedule)
    edges, tally, standings, progress = {}, Counter(), [], []
    for row in rows:
        kickoff = row["kickoff_utc"]
        for side in ("home", "away"):
            standings.append(tables.context(row, side, kickoff))
            progress.append(cups.context(row, side, kickoff))
            hit = schedule.next_match(row, side, kickoff)
            if hit is None:
                stamps, games = schedule._teams.get(row[side + "_id"], ((), ()))
                window = slice(
                    bisect_right(stamps, kickoff), bisect_right(stamps, kickoff + ks._EIGHT_DAYS)
                )
                proven = [g.kickoff for g in games[window] if schedule._proof(g, kickoff)]
                kind = "空，同一时刻两场" if len(proven) > 1 and proven[0] == proven[1] else "空"
            else:
                game = fixtures[hit["match_id"]]
                copy = (
                    hit["days"] <= 1.01
                    and game["league"] == row["league"]
                    and game[side + "_id"] == row[side + "_id"]
                    and score.get(hit["match_id"]) == (row["home_goals"], row["away_goals"])
                )
                members = (
                    [k for k, v in schedule._aliases.items() if v == hit["match_id"]]
                    if (status[hit["match_id"]] == "cancelled")
                    else [hit["match_id"]]
                )
                gone = all(status[key] == "cancelled" for key in members)
                kind = "同一场的另一份" if copy else "取消了的" if gone else "别的比赛"
            tally[kind] += 1
            where = fixtures[hit["match_id"]] if hit else row
            season = season_for(where["kickoff_utc"], where["league"])
            edges[f"{row['match_id']}|{side}"] = (
                kind,
                hit and hit["match_id"],
                where["league"],
                season,
            )
    result = dict(
        训练行=len(rows),
        训练行指纹=digest(sorted(r.items()) for r in rows),
        积分表指纹=digest(standings),
        杯赛进度指纹=digest(progress),
        边=len(edges),
        有下一场=sum(value[1] is not None for value in edges.values()),
        分类=dict(tally),
    )
    Path(output).write_text(json.dumps(dict(result=result, edges=edges), ensure_ascii=False))
    print(json.dumps(result, ensure_ascii=False, indent=1))


def compare(before, after):
    left, right = (json.loads(Path(p).read_text())["edges"] for p in (before, after))
    assert left.keys() == right.keys()
    changed = {key: (left[key], right[key]) for key in left if left[key][1] != right[key][1]}
    print("变了", len(changed), "条边")
    for (old, new), n in Counter((a[0], b[0]) for a, b in changed.values()).most_common():
        print(f"  {n:4d}  {old} → {new}")
    for name in ("同一场的另一份", "取消了的"):
        left_over = Counter((v[2], v[3]) for v in right.values() if v[0] == name)
        print("改后还剩", name, sum(left_over.values()), left_over.most_common())


if __name__ == "__main__":
    count(*sys.argv[2:]) if sys.argv[1] == "数" else compare(*sys.argv[2:])
