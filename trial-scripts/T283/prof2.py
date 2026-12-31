"""「每行查一遍」那一段：同一场的主客编号只认一次，能省多少秒。用法：prof2.py <库> <表,…> [记住]"""
import sqlite3, sys, time
from zucai import stats_archive as A
from zucai import stats_direct as D
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True); db.execute("PRAGMA cache_size=-131072")
which = sys.argv[2].split(",")
if len(sys.argv) > 3:
    real = D._ProviderTeams.sides
    seen = {}
    def sides(self, home, away, league):
        key = home, away, league
        if key not in seen: seen[key] = real(self, home, away, league)
        return seen[key]
    D._ProviderTeams.sides = sides
snap = A.RowSnapshot(which); n = [0]
def visit(t, v, r):
    if t in snap.counts: snap.add(t, v); n[0] += 1
A.STATS_MODELS = [m for m in A.STATS_MODELS if m.__tablename__ in which]
t = time.perf_counter(); A.check_stats(db, visit=visit)
print(which, sys.argv[3:], n[0], "行", round(time.perf_counter() - t, 1), "秒", {k: v for k, v in snap.finish().items()} if hasattr(snap, "finish") else "")
