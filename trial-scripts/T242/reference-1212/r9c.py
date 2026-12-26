import sys
import numpy as np
sys.path.insert(0, sys.argv[1])
from lib import *
from r9 import *
from r9b import *
rows = load_settled(sys.argv[2])
def wins(t, act): return all(O.index(act[i]) in s for i, s in t.items())
print("期号 | 正路场 打不出 | 旧选法(当时的上限) | 一张1500: 注 中率 实际 | 两张换胆: 注 至少一张中率 实际中几张")
tot = [0, 0, 0]
for r in rows:
    ms = sorted(r["rows"], key=lambda m: m["seq"])
    if len(ms) != 14 or any(not m.get("probabilities") or m.get("actual") is None for m in ms): print(r["issue_no"], "跳过"); continue
    pr = []
    for m in ms:
        p = m["probabilities"]; s = sum(p.values()); pr.append({k: p[k] / s for k in O})
    act = [m["actual"] for m in ms]; fav = favourites(pr, 0.55)
    nfail = sum(1 for i, k in fav.items() if act[i] != O[k])
    t1 = maxhit(pr, 1500); c1 = poly(pr, fav, t1)
    t729 = maxhit(pr, 729)
    best = None
    for seed in range(3):
        (a, b), s = search2(pr, fav, 1500, 0, t729, t729, iters=12000, seed=seed)
        if best is None or s > best[2]: best = (a, b, s)
    a, b, s = best
    w1 = wins(t1, act); w2 = wins(a, act) + wins(b, act); w0 = wins(t729, act)
    tot[0] += w0; tot[1] += w1; tot[2] += (w2 > 0)
    print(r["issue_no"], f"| {len(fav)} {nfail} | 729注: {'中' if w0 else '没中'} | {cost(t1)} {c1.sum():.1%} {'中' if w1 else '没中'} | {cost(a)}+{cost(b)} {s:.1%} {w2}")
print("合计 中的期数: 729注一张", tot[0], " 1500一张", tot[1], " 两张换胆", tot[2], " / 8")
