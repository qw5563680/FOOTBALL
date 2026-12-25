# 改前改后各在一份副本上跑一遍「技术数据同场证据」：多认出几对
# t218_links.py <源码根> <db 副本>
import inspect, sqlite3, sys, time
from datetime import UTC, datetime
root, db = sys.argv[1:3]; sys.path.insert(0, root + "/src")
from sqlalchemy.orm import Session
from zucai.db import get_engine
from zucai.stats_link import reconcile_technical_match_links
c = sqlite3.connect(db); old = set(c.execute("select provider_match_id,counterpart_id from result_source_links")); c.close()
t = time.time(); e = get_engine(db)
with Session(e) as s:
    r = reconcile_technical_match_links(s, datetime(2026, 12, 21, 20, 24, tzinfo=UTC)); s.commit()
e.dispose(); c = sqlite3.connect(db); new = set(c.execute("select provider_match_id,counterpart_id from result_source_links")) - old
print("改后" if "proto" in root else "改前", r, "用时", round(time.time() - t, 1), "新证据", len(new))
for a, b in sorted(new):
    print(a, b, [c.execute("select league,home_team_id,away_team_id,kickoff_utc,status from matches where match_id=?", (x,)).fetchone() for x in (a, b)], [c.execute("select home_goals,away_goals,ht_home_goals,ht_away_goals from results where match_id=?", (x,)).fetchone() for x in (a, b)])
