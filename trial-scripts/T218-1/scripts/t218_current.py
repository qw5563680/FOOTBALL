# 「本赛季」有多少场、人员那一路排多少队：三个日期
# t218_current.py <源码根> <db> <out.pkl>
import pickle, sqlite3, sys
from collections import Counter
from datetime import UTC, datetime
root, db, out = sys.argv[1:4]; sys.path.insert(0, root + "/src")
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from zucai import stats_schedule as S
from zucai.models import Match
from zucai.stats_match_identity import linked_completed_matches
from zucai.stats_people_queue import people_teams
e = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True), poolclass=NullPool)
r = {}
with Session(e) as s:
    base = datetime(2026, 12, 21, 20, 24, tzinfo=UTC)
    games = {g.match_id: g for g in s.scalars(select(Match))}
    fx = [f for f in S._detail_fixtures(s, games, S.plan(None, None, None, base), linked_completed_matches(s, as_of=base)) if f.finished and f.kickoff < base]
    for now in (base, datetime(2027, 1, 8, 12, tzinfo=UTC), datetime(2027, 3, 15, 12, tzinfo=UTC)):
        cur = {f.fixture_id: (f.league, f.season) for f in fx if S.fixture_season_region(f.kickoff, now, f.league_id, f.season) == "current"}
        t = {x.provider_id for x in people_teams(s, now)[0]}
        r[now.date().isoformat()] = (cur, t); print(root.rsplit("/", 1)[1], now.date(), "已踢完的算本赛季", len(cur), "人员排队", len(t))
pickle.dump(r, open(out, "wb"))
