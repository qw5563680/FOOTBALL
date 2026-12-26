import sys, itertools, random
import numpy as np
sys.path.insert(0, sys.argv[1])
from lib import *
from r9 import *

def inter(t1, t2):
    t = dict(t1)
    for i, s in t2.items():
        t[i] = tuple(o for o in t[i] if o in s) if i in t else s
    return t

def poly_any(probs, fav, t):
    if any(len(s) == 0 for s in t.values()): return np.zeros(16)
    return poly(probs, fav, t)

def union2(probs, fav, t1, t2):
    return poly(probs, fav, t1) + poly(probs, fav, t2) - poly_any(probs, fav, inter(t1, t2))

def search2(probs, fav, budget, kreq, t1, t2, iters=20000, seed=1):
    rnd = random.Random(seed)
    def score(a, b): return float(union2(probs, fav, a, b)[kreq:].sum())
    cur = (dict(t1), dict(t2)); cs = score(*cur); best = (dict(t1), dict(t2)); bs = cs
    for it in range(iters):
        a, b = dict(cur[0]), dict(cur[1]); t = a if rnd.random() < 0.5 else b
        if rnd.random() < 0.5:
            i = rnd.choice(list(t)); t[i] = rnd.choice(SUBSETS)
        else:
            i = rnd.choice(list(t)); j = rnd.choice([j for j in range(14) if j not in t]); t.pop(i); t[j] = rnd.choice(SUBSETS)
        if cost(a) + cost(b) > budget: continue
        s = score(a, b)
        if s > cs or rnd.random() < 0.01:
            cur, cs = (a, b), s
            if s > bs: best, bs = (dict(a), dict(b)), s
    return best, bs

if __name__ == "__main__":
    probs = probs26183(); fav = favourites(probs, 0.55)
    t729 = maxhit(probs, 729); t1500 = maxhit(probs, 1500)
    c1 = poly(probs, fav, t1500)
    print(f"一张 1458 注: 中 {c1.sum():.1%} ≥1 {c1[1:].sum():.1%} ≥2 {c1[2:].sum():.1%} ≥3 {c1[3:].sum():.1%}")
    for k in (0, 2, 3):
        best = None
        for seed in range(4):
            (a, b), s = search2(probs, fav, 1500, k, t729, t729, seed=seed)
            if best is None or s > best[2]: best = (a, b, s)
        a, b, s = best; c = union2(probs, fav, a, b)
        both = poly_any(probs, fav, inter(a, b)).sum()
        print(f"两张票(求≥{k}最大): {cost(a)}+{cost(b)} 注 至少一张中 {c.sum():.1%} ≥1 {c[1:].sum():.1%} ≥2 {c[2:].sum():.1%} ≥3 {c[3:].sum():.1%} 两张都中 {both:.1%}")
        for t in (a, b):
            print("    ", "; ".join(f"{N26183[i]}[{''.join(O[o] for o in t[i])}]" for i in sorted(t)))
