# 库里有伤停的接口比赛：旧规矩认不出赛季、或和原件页不一样的有几场（会不会改变模型读到的伤停）
import collections, json, sqlite3, sys
from datetime import datetime
root, db, sj = sys.argv[1:4]; sys.path.insert(0, root + "/src")
from zucai.stats_direct import direct_league_id, technical_season
page = json.load(open(sj)); con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
q = "select m.match_id, m.league, m.kickoff_utc, m.status, m.source from matches m where m.match_id in (select distinct match_id from match_injuries)"
c = collections.Counter(); ex = []
for m, l, k, st, src in con.execute(q):
    if src != "apif": c["不是接口那一行"] += 1; continue
    lid = direct_league_id(l); s0 = technical_season(datetime.fromisoformat(k.replace("Z", "+00:00")), lid) if lid else None
    p = page.get(m); p = p[1] if p else None
    t = "一样" if p == s0 else "没原件" if p is None else "旧规矩认不出" if s0 is None else "旧规矩认错"
    c[t] += 1
    if t not in ("一样", "没原件"): ex.append((m, l, k, st, s0, p))
print(dict(c), ex[:20])
