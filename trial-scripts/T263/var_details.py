import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
for r in db.execute("SELECT detail, COUNT(*), COUNT(DISTINCT match_id) FROM match_events WHERE event_type='Var' GROUP BY detail ORDER BY 2 DESC"): print(r)
for r in db.execute("SELECT detail, COUNT(*), COUNT(DISTINCT match_id) FROM match_events WHERE event_type='Card' GROUP BY detail ORDER BY 2 DESC"): print(r)
for r in db.execute("SELECT detail, COUNT(*), COUNT(DISTINCT match_id) FROM match_events WHERE event_type='Goal' GROUP BY detail ORDER BY 2 DESC"): print(r)
