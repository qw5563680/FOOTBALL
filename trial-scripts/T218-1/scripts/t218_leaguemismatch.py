# 接口比赛：页上写的赛事编号，和库里那一行的赛事按程序查出来的编号，对不对得上；对不上的按赛事数
# t218_leaguemismatch.py <root> <db> <seasons.json>
import json, sqlite3, sys
from collections import Counter
root, db, sj = sys.argv[1:4]
sys.path.insert(0, root + "/src")
from zucai.stats_direct import direct_league_id
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
page = json.load(open(sj)); c = Counter(); ex = {}
for m, league, k in con.execute("select match_id,league,kickoff_utc from matches where source='apif'"):
    if m not in page: c["没有页"] += 1; continue
    try: lid = direct_league_id(league)
    except Exception as e: lid = type(e).__name__
    ok = lid == page[m][0]; c["对得上" if ok else "对不上"] += 1
    if not ok: ex.setdefault((league, lid, page[m][0]), []).append((m, k[:10]))
print(dict(c)); [print(k, len(v), v[:2]) for k, v in ex.items()]
