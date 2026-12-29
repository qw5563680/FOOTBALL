"""换人事件里缺一头（只写了下场或只写了上场）的有多少。只读。用法：python3 -I half_subs.py <库>"""
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
for r in c.execute("""select player_id is null, assist_id is null, count(*), count(distinct provider_fixture_id) from match_events where event_type='subst' group by 1,2"""): print("缺下场", r[0], "缺上场", r[1], "条", r[2], "场", r[3])
for r in c.execute("""select player_id is null, count(*), count(distinct provider_fixture_id) from match_events where event_type='Card' and lower(detail) in ('red card','second yellow card','yellow red card') group by 1"""): print("红牌 缺球员", r)
