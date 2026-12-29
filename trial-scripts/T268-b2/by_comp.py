"""每个赛事：只分层（乙）和再收 0.10（壬10）差多少，按周整块重抽样。用法：by_comp.py <目录> <前缀> <基准> <比谁> [最少场数]"""
import collections, datetime as dt, glob, json, math, sys
import numpy as np
where, prefix, base, other = sys.argv[1:5]; least = int(sys.argv[5]) if len(sys.argv) > 5 else 50
rows = [r for p in sorted(glob.glob(f"{where}/{prefix}[123].jsonl")) for r in map(json.loads, open(p, encoding="utf-8")) if "id" in r]
print("场", len(rows), "口径", sorted(rows[0]["p"]))
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def loss(r, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])]))
G = collections.defaultdict(list)
for r in rows: G[r["league"]].append(r)
table = []
for league, part in G.items():
    if len(part) < least: continue
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}; idx = np.array([at[week(r)] for r in part])
    draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); n = np.bincount(idx, minlength=len(weeks))
    d = np.array([loss(r, other) - loss(r, base) for r in part]); s = np.array([r["s"][other] - r["s"][base] for r in part])
    w = np.bincount(idx, weights=d, minlength=len(weeks)); b = w[draws].sum(1) / np.maximum(n[draws].sum(1), 1)
    table.append((d.mean(), np.quantile(b, .025), np.quantile(b, .975), s.mean(), league, len(part), sum(r["real"] == "h" for r in part) / len(part) * 100, np.mean([r["p"][base][0] for r in part]) * 100, np.mean([r["p"][other][0] for r in part]) * 100, max(r["at"] for r in part)[:10]))
table.sort(reverse=True)
print("赛事", len(table))
for t in table[:14] + table[-8:]:
    print(f"{t[4]:<10} {t[5]:>5} 场  胜平负 {t[0]:+.4f} [{t[1]:+.4f}, {t[2]:+.4f}]  比分 {t[3]:+.4f}  真主胜 {t[6]:.1f} 只分层 {t[7]:.1f} 收了 {t[8]:.1f}  最后 {t[9]}")
print("整段在坏的一侧（下限 > 0）：", [(t[4], t[5], round(t[0], 4)) for t in table if t[1] > 0])
