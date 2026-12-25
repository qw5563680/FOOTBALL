"""把演出来的折合起来看。用法：an.py <a|b> <库>"""
import bisect, collections, glob, pickle, sqlite3, sys
import numpy as np, pandas as pd
which, db = sys.argv[1], sys.argv[2]; W = (0.0, 0.15, 0.3, 0.5); DAY = 86400 * 10**9
folds = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(f"{which}/part*.pkl.d/*.pkl"))]
print("折", len(folds), collections.Counter(f[0] for f in folds))
for i, w in enumerate(W[1:], 1):
    n = [f[3][i][2] for f in folds]; e = [f[3][i][3] for f in folds]; print(f"宽度 {w}: 步数 最多 {max(n)}、中位 {int(np.median(n))}，超过 500 的折 {sum(x > 500 for x in n)}，超过 450 的 {sum(x > 450 for x in n)}；一次拟合 {np.median([f[3][i][1] for f in folds]):.1f} 秒")
print("不开：一次拟合", round(float(np.median([f[3][0][1] for f in folds])), 1), "秒；准备一折", round(float(np.median([f[2] for f in folds])), 1), "秒；没见过的队出现", sum(f[3][0][7] for f in folds), "场，其中用上组的水平", sum(f[3][2][8] for f in folds), "场；并列", [f[3][2][4] for f in folds][-3:], "分组", folds[-1][3][2][5])
rows = []
for f in folds:
    for m, r in f[4].items(): rows.append((f[0], m, *r))
B = np.array([r[0] for r in rows]); L = np.array([r[2] for r in rows]); K = np.array([r[3] for r in rows]); HG = np.array([r[6] for r in rows], int); AG = np.array([r[7] for r in rows], int); wk = (K - 4 * DAY) // (7 * DAY)
P = np.array([[r[8 + i][:5] for i in range(4)] for r in rows], float); HF = np.array([[np.nan if r[8 + i][5] is None else r[8 + i][5] for i in range(4)] for r in rows], float)
hit = np.where(HG > AG, 0, np.where(HG == AG, 1, 2)); had = -np.log(np.maximum(P[np.arange(len(rows)), :, hit], 1e-15)); crs = -np.log(np.maximum(P[:, :, 3], 1e-15)); ttg = -np.log(np.maximum(P[:, :, 4], 1e-15)); hf = -np.log(np.maximum(HF, 1e-15))
def boot(d, w):
    u, inv = np.unique(w, return_inverse=True); s, c = np.bincount(inv, weights=d), np.bincount(inv); i = np.random.default_rng(3301).integers(0, len(u), (2000, len(u))); return np.percentile(s[i].sum(1) / c[i].sum(1), [2.5, 97.5])
def show(t, m):
    if m.sum() < 30: print(t, int(m.sum()), "场，太少"); return
    for i, w in enumerate(W[1:], 1):
        o = []
        for n, X in (("胜平负", had), ("比分", crs), ("总进球", ttg), ("半全场", hf)):
            d = (X[:, i] - X[:, 0])[m]; ok = ~np.isnan(d); lo, hi = boot(d[ok], wk[m][ok]); o.append(f"{n} {d[ok].mean():+.5f} [{lo:+.4f},{hi:+.4f}]")
        print(f"{t:10s} {int(m.sum()):6d} {w}: " + " | ".join(o))
sel = B == "选参"; ls = crs[sel].mean(0) if sel.any() else None
if ls is not None:
    best = ls.min(); inside = [i for i in range(4) if ls[i] - best < 0.0005]; print("选参窗口 比分每场", [round(float(x), 5) for x in ls], "→ 选出", W[inside[0]], "（让 0.0005 以内：", [W[i] for i in inside], "）")
for b in ("选参", "留出", "参考"): show(b, B == b)
for l in ("英超", "欧冠", "中超", "欧预赛"):
    show(l + "三块", L == l)
    show(l + "近两块", (L == l) & (B != "参考"))
    show(l + "参考", (L == l) & (B == "参考"))
show("欧罗巴欧协联", np.isin(L, ["欧罗巴", "欧协联"]))
show("五大（三块合计）", np.isin(L, ["英超", "西甲", "意甲", "德甲", "法甲"]))
T = {"英冠": "英超", "英甲": "英冠", "德乙": "德甲", "德丙": "德乙", "法乙": "法甲", "荷乙": "荷甲", "葡甲": "葡超", "日乙": "日职", "韩职K2": "韩职", "挪甲": "挪超", "瑞典超甲": "瑞超"}; low = {h: l for l, h in T.items()}
seen = collections.defaultdict(list)
q = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
for l, h, a, k in q.execute("select m.league, m.home_team_id, m.away_team_id, m.kickoff_utc from matches m join results r on r.match_id = m.match_id"):
    if l in T or l in low:
        k = pd.Timestamp(k); k = (k.tz_localize("UTC") if k.tzinfo is None else k).value; seen[h, l].append(k); seen[a, l].append(k)
for v in seen.values(): v.sort()
def was(t, l, k):
    v = seen.get((t, l)); i = bisect.bisect_left(v, k) if v else 0; return i > 0 and k - v[i - 1] < 365 * DAY
team = [(r[4], r[5]) for r in rows]
def bias(t, ok, mask=None):
    idx = [(j, s) for j in range(len(rows)) if mask is None or mask[j] for s in (0, 1) if ok(L[j], K[j], team[j][s])]
    if len(idx) < 30: print(t, len(idx), "队次，太少"); return
    J = np.array([j for j, _ in idx]); S = np.array([s for _, s in idx]); real = np.where(S == 0, HG[J] - AG[J], AG[J] - HG[J]); o = []
    for i, w in enumerate(W):
        win = np.where(S == 0, P[J, i, 0], P[J, i, 2]); pts = 3 * win + P[J, i, 1]; o.append(f"{w}: 每100场算赢 {100 * win.mean():.1f}、每场分差 {(pts - (3 * (real > 0) + (real == 0))).mean():+.3f}")
    print(f"{t} {len(J)} 队次，真赢 {100 * (real > 0).mean():.1f} | " + " | ".join(o))
up = lambda l, k, t: l in low and was(t, low[l], k); dn = lambda l, k, t: l in T and was(t, T[l], k)
bias("升上来的", up); bias("降下来的", dn); bias("升上英超的", lambda l, k, t: l == "英超" and up(l, k, t)); bias("英超别的队", lambda l, k, t: l == "英超" and not up(l, k, t)); bias("升上英冠的", lambda l, k, t: l == "英冠" and up(l, k, t)); bias("升上来的·参考块", up, B == "参考"); bias("升上来的·近两块", up, B != "参考"); bias("降下来的·近两块", dn, B != "参考")
bias("升上英超·参考块", lambda l, k, t: l == "英超" and up(l, k, t), B == "参考"); bias("升上英超·近两块", lambda l, k, t: l == "英超" and up(l, k, t), B != "参考")
for s0, s1, n in (("2022-08", "2023-07", "22-23"), ("2023-08", "2024-07", "23-24"), ("2024-08", "2025-07", "24-25"), ("2025-08", "2026-07", "25-26"), ("2026-08", "2027-07", "26-27")):
    m = (K >= pd.Timestamp(s0, tz="UTC").value) & (K < (pd.Timestamp(s1, tz="UTC") + pd.offsets.MonthBegin(1)).value)
    d = (had[:, 3] - had[:, 0]); e = m & (L == "英超"); print(f"英超 {n}: {int(e.sum())} 场 0.3 差 {(had[:, 2] - had[:, 0])[e].mean():+.5f}、0.5 差 {d[e].mean():+.5f}"); bias(f"  升上英超 {n}", lambda l, k, t: l == "英超" and up(l, k, t), m)
