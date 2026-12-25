# 新模型读伤停时用的赛季：哪些还没踢（和今季已踢）的比赛因为目录窗口过了认不出赛季，读不到伤停；看原件页的赛季能补回几场
# t218_inj_scope.py <main> <arc> <db> <today>
import glob, json, sqlite3, sys
from collections import Counter
from datetime import datetime
main, arc, db, today = sys.argv[1:5]
sys.path.insert(0, main + "/src")
from zucai.features.injuries import _catalogue_injury_routes
from zucai.stats_scope import catalogue_season, unsupported_reason, LEGACY_INJURY_LEAGUES
from zucai.stats_link import provider_season
from zucai.stats_direct import direct_league_id
routes = _catalogue_injury_routes()
print("按目录读伤停的赛事", len(routes), sorted(routes.items(), key=lambda x: x[1])[:80])
P = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
truth = {}
for p in glob.glob(f"{arc}/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if p.endswith(".meta.json"): continue
    for g in json.load(open(p, encoding="utf-8"))["response"]:
        truth[str(g["fixture"]["id"])] = g["league"]["season"]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
c = Counter(); ex = {}
for m, src, l, k, st, cp in con.execute("select match_id,source,league,kickoff_utc,status,counterpart_id from matches where kickoff_utc>='2026-07-01' and status<>'cancelled'"):
    code = routes.get(l)
    if code is None: continue
    s = catalogue_season(code, P(k))
    when = "以后" if k[:10] >= today else "以前"
    if s is None:
        f = m[5:] if src == "apif" else (cp or "")[5:]
        t = truth.get(f)
        why = "窗口外"
        ok = t is not None and unsupported_reason(code, t, "injuries") is None
        c[(when, src, l, "认不出", "原件页有赛季" if t else "原件页没有", "目录写给伤停" if ok else "目录写不给" if t else "")] += 1
        ex.setdefault((when, src, l), (m, k[:10], t))
    else:
        c[(when, src, "全部", "认得出", "给" if unsupported_reason(code, s, "injuries") is None else "不给", "")] += 1
for k, v in sorted(c.items(), key=lambda x: (x[0][3], -x[1])): print(v, k)
print(ex)
