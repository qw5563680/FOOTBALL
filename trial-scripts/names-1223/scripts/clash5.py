"""5 支英甲撞车的队：把临时身份和正式身份名下的比赛合起来按开球时间排，列出相隔不到 48 小时的相邻两场（同一分钟、对手一样的算同一场的两份，不算）。
只读；是我自己的粗数法，不是程序的 collision_check，只当线索。用法：clash5.py <feeds.db>"""
import sqlite3, sys
from datetime import datetime, timedelta
db = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro&immutable=1", uri=True)
name = dict(db.execute("select id, name from teams")); rid = {v: k for k, v in name.items()}
res = dict(db.execute("select match_id, home_goals || ':' || away_goals from results"))
ts = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
for pid, cn in (("74", "谢周三"), ("1348", "米尔顿"), ("1349", "奥德汉姆"), ("1356", "布莱克浦"), ("1376", "诺茨郡")):
    ids = [x for x in (rid.get("apif:team:" + pid), rid.get(cn)) if x is not None]
    q = "select match_id, source, league, home_team_id, away_team_id, kickoff_utc, status from matches where status != 'cancelled' and (home_team_id in (%s) or away_team_id in (%s))" % (",".join("?" * len(ids)), ",".join("?" * len(ids)))
    g = sorted(db.execute(q, ids * 2), key=lambda r: r[5])
    hits = []
    for a, b in zip(g, g[1:]):
        d = ts(b[5]) - ts(a[5])
        if d >= timedelta(hours=48):
            continue
        opp = lambda r: r[4] if r[3] in ids else r[3]
        if d <= timedelta(hours=3) and (a[1] != b[1] or opp(a) == opp(b)):
            continue  # 同一场的两份
        hits.append((d, a, b))
    print(cn, pid, "比赛", len(g), "；不到 48 小时的相邻两场", len(hits))
    for d, a, b in hits[:6]:
        f = lambda r: f"{r[0]} {r[2]} {r[5][:16]} {name[r[3]][:14]}–{name[r[4]][:14]} {r[6]} {res.get(r[0], '')}"
        print("   %.1f 小时｜" % (d.total_seconds() / 3600), f(a), "｜", f(b))
