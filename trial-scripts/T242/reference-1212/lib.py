"""Offline, read-only paper analysis of 14-match / pick-nine layouts. No network, no writes outside scratch."""
import json, itertools, math
import numpy as np

O = "hda"
N14 = 3 ** 14
_digits = None

def digits():
    global _digits
    if _digits is None:
        n = np.arange(N14, dtype=np.int32)
        _digits = np.stack([((n // 3 ** i) % 3).astype(np.int8) for i in range(14)], axis=1)
    return _digits

def code_of(outcomes):  # list of 14 chars
    return sum(O.index(o) * 3 ** i for i, o in enumerate(outcomes))

def logp_all(probs):
    d = digits(); lp = np.zeros(N14)
    for i, p in enumerate(probs):
        lp += np.log(np.array([p[k] for k in O]))[d[:, i]]
    return lp

def favourites(probs, tau):
    """index -> favourite outcome idx for matches whose top probability >= tau"""
    out = {}
    for i, p in enumerate(probs):
        k = max(O, key=p.get)
        if p[k] >= tau:
            out[i] = O.index(k)
    return out

def failures_all(probs, tau):
    d = digits(); f = np.zeros(N14, dtype=np.int8)
    for i, k in favourites(probs, tau).items():
        f += (d[:, i] != k)
    return f

def top_mask(lp, budget, allowed=None):
    score = lp if allowed is None else np.where(allowed, lp, -np.inf)
    idx = np.argpartition(-score, budget)[:budget]
    idx = idx[np.isfinite(score[idx])]
    m = np.zeros(N14, dtype=bool); m[idx] = True
    return m

def rect_mask(sel):  # sel: list of 14 lists of outcome chars
    d = digits(); m = np.ones(N14, dtype=bool)
    for i, s in enumerate(sel):
        ok = np.zeros(3, dtype=bool)
        for o in s: ok[O.index(o)] = True
        m &= ok[d[:, i]]
    return m

def p13(mask, lp):
    """probability that the best line has exactly 13 correct"""
    codes = np.flatnonzero(mask); d = digits()[codes].astype(np.int32)
    neigh = []
    for i in range(14):
        base = codes - d[:, i] * 3 ** i
        for o in range(3):
            c = base + o * 3 ** i
            neigh.append(c[d[:, i] != o])
    neigh = np.unique(np.concatenate(neigh))
    neigh = neigh[~mask[neigh]]
    return float(np.exp(lp[neigh]).sum()), neigh

def best_rect(probs, budget):
    """max-coverage single rectangle (same rule as the repo: top-k outcomes per match)"""
    opts = []
    for p in probs:
        r = sorted(O, key=p.get, reverse=True); c = [p[r[0]], p[r[0]] + p[r[1]], 1.0]
        opts.append((r, c))
    states = {1: (1.0, ())}
    for r, c in opts:
        new = {}
        for lines, (cov, ch) in states.items():
            for size in (1, 2, 3):
                L = lines * size
                if L > budget: continue
                v = cov * c[size - 1]
                if L not in new or new[L][0] < v: new[L] = (v, ch + (size,))
        states = new
    lines, (cov, ch) = max(states.items(), key=lambda kv: (kv[1][0], -kv[0]))
    sel = [opts[i][0][:s] for i, s in enumerate(ch)]
    return lines, cov, sel

def frontier(probs_sub, max_cost):
    """for a set of matches: best coverage for each exact cost (top-k outcomes per match)"""
    states = {1: (1.0, ())}
    for p in probs_sub:
        r = sorted(O, key=p.get, reverse=True); c = [p[r[0]], p[r[0]] + p[r[1]], 1.0]
        new = {}
        for lines, (cov, ch) in states.items():
            for size in (1, 2, 3):
                L = lines * size
                if L > max_cost: continue
                v = cov * c[size - 1]
                if L not in new or new[L][0] < v: new[L] = (v, ch + (r[:size],))
        states = new
    return states

def load_settled(path):
    return [json.loads(l) for l in open(path)]

P26183 = [(.3743,.2612,.3645),(.2674,.2238,.5088),(.6982,.1747,.1271),(.6106,.1984,.1910),(.2772,.2242,.4986),(.7190,.1638,.1172),(.4958,.2231,.2811),(.6499,.1968,.1533),(.3753,.2232,.4014),(.3531,.2645,.3823),(.5303,.2492,.2205),(.6095,.2087,.1818),(.0613,.1015,.8372),(.7045,.1609,.1345)]
N26183 = ["富勒姆-布伦特","伊普斯-纽卡斯","利物浦-利兹联","曼城-切尔西","科隆-莱比锡","多特-奥格斯","帕德博-埃沃斯","斯图加-柏林联","门兴-法兰克","莱切-萨索洛","科莫-博洛尼","比利亚-巴列卡","马拉加-巴萨","贝蒂斯-桑坦德"]
def probs26183():
    out = []
    for h, d, a in P26183:
        s = h + d + a
        out.append({"h": h / s, "d": d / s, "a": a / s})
    return out
