# 人员那一路排的球队，改前改后一不一样
import pickle, sqlite3, sys
from datetime import UTC, datetime
root, db, out = sys.argv[1:4]; sys.path.insert(0, root + "/src")
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from zucai.stats_people_queue import people_teams
r = {}
e = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True), poolclass=NullPool)
with Session(e) as s:
    for now in (datetime(2026, 12, 21, 20, 24, tzinfo=UTC), datetime(2027, 1, 8, 12, tzinfo=UTC)):
        v = people_teams(s, now); r[now.isoformat()] = sorted(map(repr, v[0] if isinstance(v, tuple) else v))
pickle.dump(r, open(out, "wb")); print({k: len(v) for k, v in r.items()})
