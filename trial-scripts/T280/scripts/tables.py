"""tables.py <real.pkl> <router.pkl> <table.npz> <出口.json>：单子附一要的表，数全从存下来的结果里算。"""
import json, pickle, sys
from collections import Counter
import numpy as np

def cells(a, b, m, wk, seed):
    rng = np.random.default_rng(seed); u, i = np.unique(wk[m], return_inverse=True); pick = rng.integers(0, len(u), (2000, len(u))); o = []
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); s, c = np.bincount(i, d), np.bincount(i); q = s[pick].sum(1) / c[pick].sum(1)
        o.append((d.mean(), np.quantile(q, .025), np.quantile(q, .975)))
    return o

def show(o):
    f = lambda v: f"{v:+.2f}".replace("-", "−")
    return " | ".join(f"{f(m)}（{f(a)} 到 {f(b)}）" for m, a, b in o)

info, R, _ = pickle.load(open(sys.argv[1], "rb")); nat = np.array([i[2] for i in info]); kind = np.array([i[3] for i in info]); comp = np.array([i[1] for i in info]); wk = np.array([i[5] for i in info])
women = np.isin(comp, ["奥运女足", "女亚洲杯", "女东亚锦", "亚运女足"]); W = sorted(R); base = R[W[0]]
G = {"国家队，全部": nat, "其中成年男子": nat & (kind == "national"), "其中青年": nat & (kind != "national") & ~women, "其中女子": nat & women, "联赛": kind == "league", "国内杯赛": kind == "cup", "欧战": kind == "uefa", "全部比赛": np.ones(len(nat), bool)}
one = []
for g, m in G.items():
    for w in W[1:]:
        if g in ("其中青年", "其中女子", "联赛", "国内杯赛", "欧战") and w != 0.6: continue
        one.append(f"| {g} | {m.sum():,} | {base[m,0].mean():.4f}｜{base[m,1].mean():.4f} | {w} | {show(cells(R[w], base, m, wk, 3301))} | {int(base[m,2].sum()):,} → {int(R[w][m,2].sum()):,} |")
by = []
for c, n in Counter(comp[nat]).most_common():
    if n >= 40:
        m = comp == c; by.append(f"| {c} | {n} | {show(cells(R[0.6], base, m, wk, 3301))} | {int(base[m,2].sum())} → {int(R[0.6][m,2].sum())} |")
move = {}
for name, m in (("国家队", nat), ("别的", ~nat)):
    for w in W[1:]:
        d = 100 * np.abs(R[w][m, 3:6] - base[m, 3:6]); move[f"{name} {w}"] = (round(d.max(), 1 if name == "国家队" else 2), round(d.max(1).mean(), 2))

Z = pickle.load(open(sys.argv[2], "rb")); T = np.load(sys.argv[3]); idx = np.array(Z["idx"]); Q = Z["res"]; n2 = np.array(Q["national"]); c2 = T["competition"].astype(str)[idx]; w2 = T["day"].astype("datetime64[D]").astype(int)[idx] // 7
A = lambda c, w: np.array(Q[c, w, "不拉"], float)
two, by2, cal = [], [], []
for cand, label in (("乙", "`t164-b`"), ("甲", "`t164-a`")):
    b = A(cand, 0.0)
    for g, m in (("国家队", n2), ("杯赛、欧战这些", ~n2)):
        for w in (0.4, 0.6, 0.8):
            a = A(cand, w); two.append(f"| {label} | {g} | {m.sum():,} | {b[m,0].mean():.4f}｜{b[m,1].mean():.4f} | {w} | {show(cells(a, b, m, w2, 7))} | {int(b[m,2].sum()):,} → {int(a[m,2].sum()):,} |")
    a = A(cand, 0.6)
    for c in [c for c, n in Counter(c2[n2]).most_common() if n >= 40]:
        m = c2 == c; by2.append(f"| {label} | {c} | {m.sum()} | {show(cells(a, b, m, w2, 7))} | {int(b[m,2].sum())} → {int(a[m,2].sum())} |")
score = np.array([(T["truth"][2 * i], T["truth"][2 * i + 1]) for i in idx], float)
for cand, label in (("乙", "`t164-b`"), ("甲", "`t164-a`")):
    for w in (0.0, 0.6):
        a = A(cand, w); home = a[:, 3] >= a[:, 5]; fav = np.where(home, a[:, 3], a[:, 5]); won = np.where(home, score[:, 0] > score[:, 1], score[:, 0] < score[:, 1]); row = [f"{100*fav[n2].mean():.1f}／{100*won[n2].mean():.1f}"]
        for lo, hi in ((.55, .65), (.65, .75), (.75, 1.01)):
            m = n2 & (fav >= lo) & (fav < hi); row.append(f"{m.sum()} 场，{100*fav[m].mean():.1f}／{100*won[m].mean():.1f}")
        cal.append(f"| {label} | {w:g} | " + " | ".join(row) + " |")
json.dump(dict(one=one, by=by, move=move, two=two, by2=by2, cal=cal), open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k in ("one", "by", "two", "by2", "cal"): print(k); print("\n".join(locals()[k]))
print(move)
