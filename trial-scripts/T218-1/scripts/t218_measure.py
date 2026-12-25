# 改前改后各跑一遍：每场接口比赛认出的赛季；技术数据排队里的比赛；两份结果存盘再比
# t218_measure.py <源码根> <db> <arc> <out.pkl>   （改后那一遍带环境变量 PROTO_SEASONS）
import json, os, pickle, sqlite3, sys, time
from collections import Counter
from datetime import UTC, datetime
root, db, arc, out = sys.argv[1:5]
sys.path.insert(0, root + "/src")
import inspect
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from zucai import stats_direct as D, stats_schedule as S
from zucai.models import Match
from sqlalchemy import select
new = "match_id" in inspect.signature(D.technical_season).parameters
now = datetime(2026, 12, 21, 20, 24, tzinfo=UTC)
def con():
    return sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
P = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
t0 = time.time(); seasons = {}
for m, l, k, st in con().execute("select match_id, league, kickoff_utc, status from matches where source='apif'"):
    lid = D.direct_league_id(l)
    if lid is None: continue
    seasons[m] = (st, l, k, D.technical_season(P(k), lid, m) if new else D.technical_season(P(k), lid))
engine = create_engine("sqlite://", creator=con, poolclass=NullPool)
fixtures = {}
with Session(engine) as s:
    games = {g.match_id: g for g in s.scalars(select(Match))}
    from zucai.stats_match_identity import linked_completed_matches
    done = linked_completed_matches(s, as_of=now)
    sel = S.plan(None, None, None, now)
    for f in S._detail_fixtures(s, games, sel, done):
        fixtures[f.fixture_id] = (f.league_id, f.season, f.league, f.kickoff.isoformat()[:10], bool(f.direct), f.context is not None)
pickle.dump((seasons, fixtures), open(out, "wb"))
print("用新函数" if new else "用旧函数", "认不出", Counter(v[0] for v in seasons.values() if v[3] is None), "排队里的比赛", len(fixtures), "用时", round(time.time() - t0, 1))
