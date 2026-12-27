"""Read-only: explain every edge that changed between two edge files, and what still points at a game never played."""
import json, sqlite3, sys
from collections import Counter, defaultdict
from datetime import datetime
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
M = {r[0]: r[1:] for r in con.execute("SELECT match_id, league, kickoff_utc, status, home_team_id, away_team_id FROM matches")}
T = {r[0]: r[1] for r in con.execute("SELECT id, name FROM teams")}
A, B = (json.load(open(p)) for p in sys.argv[2:4])
mem = {k: set(v) for k, v in B["members"].items()}
a, b = A["edges"], B["edges"]
ts = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
def own(row, target):
    if target in mem.get(row, {row}): return True
    x, y = M[row], M[target]
    return x[0] == y[0] and x[3:] == y[3:] and abs((ts(x[1]) - ts(y[1])).total_seconds()) <= 86400
def kind(row, v):
    if v is None: return "空"
    if own(row, v[0]): return "自己那场"
    return {"finished": "踢完的", "cancelled": "取消的", "scheduled": "没踢的"}[M[v[0]][2]]
c = Counter(); ex = defaultdict(list)
for k in a:
    row = k.split("|")[0]
    if (a[k] and a[k][:2]) == (b[k] and b[k][:2]): continue
    if a[k] and b[k] and a[k][1] == b[k][1]: c["同一时刻换代表"] += 1; continue
    key = kind(row, a[k]) + " → " + kind(row, b[k]); c[key] += 1; ex[key].append((k, a[k], b[k]))
print("变了", sum(c.values()));  [print("  ", n, k) for k, n in c.most_common()]
for key, v in ex.items():
    lg = Counter((M[x[0].split("|")[0]][0], M[x[0].split("|")[0]][1][:4]) for x in v)
    print(key, lg.most_common(8))
print("改后还指着的：", Counter(kind(k.split("|")[0], v) for k, v in b.items()))
for what in ("自己那场", "取消的", "没踢的"):
    print(what, Counter((M[v[0]][0], M[v[0]][1][:4]) for k, v in b.items() if kind(k.split("|")[0], v) == what).most_common(14))
if len(sys.argv) > 4:
    for x in ex.get(sys.argv[4], [])[: int(sys.argv[5])]:
        r = M[x[0].split("|")[0]]; print(x[0], T[r[3]], T[r[4]], x[1], x[2])
