"""最后这一版认出多少张教练红牌、多久。只读，断网。"""
import collections, json, sqlite3, sys, time
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import history
db = sys.argv[1]
raw = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
with Session(create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True))) as s:
    t = time.time(); cards = history._coach_cards(s); print("行", len(cards), "场", len({c[0] for c in cards}), round(time.time() - t, 1), "秒")
for fixture in sorted({c[0] for c in cards}, key=int):
    m = raw.execute("select m.league, m.kickoff_utc, h.name, a.name from match_events e join matches m on m.match_id=e.match_id join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id where e.provider_fixture_id=? limit 1", (fixture,)).fetchone()
    print(fixture, m, [c[1:] for c in cards if c[0] == fixture])
