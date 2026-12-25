"""看里昂、和 5 支英甲撞车的队，在别名表里哪些赛事有条目；法国杯别名表里有哪些队。用法：lyon.py <api_football.json> <feeds.db>"""
import json, sqlite3, sys
al = json.load(open(sys.argv[1], encoding="utf-8"))
print("别名表赛事数", len(al))
for name in ("里昂", "南锡", "谢周三", "米尔顿", "奥德汉姆", "诺茨郡", "布莱克浦", "查尔顿", "米尔沃尔"):
    hits = [(lg, pid, e.get("status")) for lg, rows in al.items() if isinstance(rows, dict) for pid, e in rows.items() if isinstance(e, dict) and e.get("canonical") == name]
    print(name, hits[:8])
for lg in ("法国杯", "英甲", "英锦标赛", "英足总杯", "英联赛杯"):
    rows = al.get(lg)
    print(lg, "条目数", len(rows) if isinstance(rows, dict) else rows)
db = sqlite3.connect("file:" + sys.argv[2] + "?mode=ro&immutable=1", uri=True)
for mid in ("apif:1653659", "jc:2043584"):
    for r in db.execute("select m.match_id, m.league, m.kickoff_utc, m.status, h.name, a.name, m.counterpart_id from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id where m.match_id=?", (mid,)):
        print(r)
