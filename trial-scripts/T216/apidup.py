"""Read-only: two finished rows of the same provider, same teams, close in time — equal scores suggest one game with two ids."""
import sqlite3, sys, datetime
from collections import Counter, defaultdict
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
T = {r[0]: r[1] for r in c.execute("SELECT id,name FROM teams")}
R = {r[0]: (r[1], r[2]) for r in c.execute("SELECT match_id,home_goals,away_goals FROM results")}
f = lambda x: datetime.datetime.fromisoformat(x.replace("Z", "+00:00"))
by = defaultdict(list)
for m, l, k, h, a, s in c.execute("SELECT match_id,league,kickoff_utc,home_team_id,away_team_id,status FROM matches WHERE status='finished'"):
    by[min(h, a), max(h, a)].append((k, m, l, h, a))
out = Counter(); ex = defaultdict(list)
for v in by.values():
    v.sort()
    for i, x in enumerate(v):
        for y in v[i + 1:]:
            g = (f(y[0]) - f(x[0])).total_seconds() / 3600
            if g > 96: break
            sx, sy = x[1].split(":")[0], y[1].split(":")[0]
            if sx != sy: continue
            rx, ry = R.get(x[1]), R.get(y[1])
            if rx is None or ry is None: continue
            swapped = x[3] != y[3]
            same = rx == (ry[::-1] if swapped else ry)
            b = "0时" if g == 0 else "≤3时" if g <= 3 else "≤24时" if g <= 24 else "≤72时" if g <= 72 else "≤96时"
            key = (sx, x[2] if x[2] == y[2] else x[2] + "／" + y[2], b, "比分同" if same else "比分不同", "主客反" if swapped else "主客同")
            out[key] += 1; ex[key].append((round(g, 1), T[x[3]], T[x[4]], x[1], x[0][:16], rx, y[1], y[0][:16], ry))
for k, n in out.most_common(): print(n, k)
print()
for k, v in ex.items():
    if k[3] == "比分同" and k[1] != "国际友谊赛":
        for e in v[:6]: print(k[1:], e)
print()
for k, v in ex.items():
    if k[3] == "比分同" and k[1] == "国际友谊赛":
        for e in v[:12]: print(k[1:], e)
