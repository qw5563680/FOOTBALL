import sys, itertools, random, json
import numpy as np
sys.path.insert(0, sys.argv[1])
from lib import *

SUBSETS = [s for n in (1, 2, 3) for s in itertools.combinations(range(3), n)]

def poly(probs, fav, ticket, kmax=14):
    """ticket: dict match-> tuple of outcome idx (included). returns coefficients c[j]=P(win and exactly j favourite failures over all 14)"""
    c = np.zeros(kmax + 2); c[0] = 1.0
    for i, p in enumerate(probs):
        pv = [p[k] for k in O]
        if i in fav:
            k = fav[i]
            if i in ticket:
                a = pv[k] if k in ticket[i] else 0.0; b = sum(pv[o] for o in ticket[i] if o != k)
            else:
                a = pv[k]; b = 1 - pv[k]
            c = a * c + b * np.concatenate(([0.0], c[:-1]))
        else:
            a = sum(pv[o] for o in ticket[i]) if i in ticket else 1.0
            c = a * c
    return c

def cost(ticket):
    n = 1
    for s in ticket.values(): n *= len(s)
    return n

def maxhit(probs, budget):
    """repo rule: choose 9 matches, top-k outcomes, max coverage"""
    states = {(0, 1): (1.0, {})}
    for i, p in enumerate(probs):
        r = sorted(range(3), key=lambda o: p[O[o]], reverse=True); cum = [p[O[r[0]]], p[O[r[0]]] + p[O[r[1]]], 1.0]
        new = dict(states)
        for (cnt, lines), (cov, tk) in states.items():
            if cnt == 9: continue
            for size in (1, 2, 3):
                L = lines * size
                if L > budget: continue
                key = (cnt + 1, L); v = cov * cum[size - 1]
                if key not in new or new[key][0] < v:
                    t2 = dict(tk); t2[i] = tuple(sorted(r[:size])); new[key] = (v, t2)
        states = new
    (cnt, lines), (cov, tk) = max(((k, v) for k, v in states.items() if k[0] == 9), key=lambda kv: (kv[1][0], -kv[0][1]))
    return tk

def search(probs, fav, budget, kreq, start, iters=4000, seed=1, weight=None):
    """hill-climb to maximise P(win and >=kreq favourite failures) (or weighted sum of coefficients)"""
    rnd = random.Random(seed)
    def score(t):
        c = poly(probs, fav, t)
        return float(c[kreq:].sum()) if weight is None else float((c[:len(weight)] * weight).sum())
    best = dict(start); bs = score(best)
    cur = dict(best); cs = bs
    for it in range(iters):
        t = dict(cur)
        if rnd.random() < 0.5:
            i = rnd.choice(list(t)); t[i] = rnd.choice(SUBSETS)
        else:
            i = rnd.choice(list(t)); out = [j for j in range(14) if j not in t]
            j = rnd.choice(out); s = t.pop(i); t[j] = rnd.choice(SUBSETS)
        if cost(t) > budget: continue
        s = score(t)
        if s > cs or rnd.random() < 0.02:
            cur, cs = t, s
            if s > bs: best, bs = dict(t), s
    return best, bs

def show(name, probs, fav, t, names=None):
    c = poly(probs, fav, t)
    s = f"{name}: {cost(t)} 注 中 {c.sum():.1%} | 中且正路打不出≥1场 {c[1:].sum():.1%} ≥2场 {c[2:].sum():.1%} ≥3场 {c[3:].sum():.1%}"
    print(s)
    if names:
        print("    ", "; ".join(f"{names[i]}[{''.join(O[o] for o in t[i])}]" for i in sorted(t)))

if __name__ == "__main__":
    probs = probs26183(); fav = favourites(probs, 0.55)
    t864 = maxhit(probs, 864); t1500 = maxhit(probs, 1500)
    show("现在的选法 上限864", probs, fav, t864, N26183)
    show("现在的选法 上限1500", probs, fav, t1500, N26183)
    for k in (2, 3):
        best = None
        for seed in range(6):
            t, s = search(probs, fav, 1500, k, t1500 if seed % 2 == 0 else t864, seed=seed)
            if best is None or s > best[1]: best = (t, s)
        show(f"只求『中且正路打不出≥{k}场』最大", probs, fav, best[0], N26183)
