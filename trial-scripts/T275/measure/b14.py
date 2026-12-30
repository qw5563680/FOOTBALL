"""T275 整个开关自己量一遍：联赛两个数、第二场一个数（草稿），再加附四（国内杯赛、欧战、国家队、别的各学平局、一边倒两个数）。
训练行用当月那份模型自己的数，近的比赛多算（半衰期两年），联赛、非联赛各学各的；每个月初重学，考当月。比分两种扣法都算：照一百个格子、照竞彩比分那 31 格（大考挑参数用的那种）。
b14.py <table.npz> <walk> <src> <groups/w2.py> <tiec.npz> <y3b.npz> <出口.npz> <1＝训练用没改过的比分> <从哪个月> <到哪个月>"""
import sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, sys.argv[3])
from zucai.predict.goal_pricing.same_level_form import competition_kind
t0 = time.time(); say = lambda *a: print(*a, flush=True); RAW = sys.argv[8] == "1"
T = np.load(sys.argv[1]); walk = Path(sys.argv[2]); day = T["day"].astype("datetime64[D]").astype(int); n = len(day); side = np.repeat(np.arange(n), 2)
league = T["league"].astype(bool); form, context, person = (T[k].astype(float) for k in ("form", "context", "personnel")); swap = np.arange(2 * n) ^ 1
src = Path(sys.argv[4]).read_text(encoding="utf-8"); a, b = src.index("def newton("), src.index("LF = {"); exec(src[a:b])
x = np.column_stack([form, context[:, :5], context[:, 5:], context[swap][:, 5:], person]); k = x.shape[1]; fc = 32
G = np.arange(10); LFAC = np.cumsum(np.log(np.maximum(G, 1))); hh, aa = np.divmod(np.arange(100), 10); eq = hh == aa; tot = hh + aa; gap = hh - aa
S = np.stack([eq.astype(float), gap ** 2 / 4], 1); TOT = np.equal.outer(np.arange(19), tot).astype(float); D = eq[:, None].astype(float); D2 = np.stack([eq & (hh <= 1), eq & (hh >= 2)], 1).astype(float)
WINS = [(1, 0), (2, 0), (2, 1), (3, 0), (3, 1), (3, 2), (4, 0), (4, 1), (4, 2), (5, 0), (5, 1), (5, 2)]
def cell(h, a): return WINS.index((h, a)) if (h, a) in WINS else 12 if h > a else 13 + min(h, 4) if h == a else 18 + (WINS.index((a, h)) if (a, h) in WINS else 12)
CLS = np.array([cell(h, a) for h, a in zip(hh.tolist(), aa.tolist())]); CRS = np.equal.outer(CLS, np.arange(31)).astype(float); assert CRS.sum(0).min() > 0
def grids(lh, la, rho):
    h, a = np.exp(lh), np.exp(la); r = np.clip(rho, -0.999 / np.maximum(h, a), 0.999 / np.maximum(1.0, h * a)); J = (G[None, :] * lh[:, None] - LFAC)[:, :, None] + (G[None, :] * la[:, None] - LFAC)[:, None, :]
    J[:, 0, 0] += np.log1p(-h * a * r); J[:, 0, 1] += np.log1p(h * r); J[:, 1, 0] += np.log1p(a * r); J[:, 1, 1] += np.log1p(-r); P = np.exp(J - J.max((1, 2), keepdims=True)).reshape(len(lh), 100); return P / P.sum(1, keepdims=True)
R = np.stack([hh > aa, eq, hh < aa], 1).astype(float); Gt = np.stack([np.minimum(tot, 7) == t for t in range(8)], 1).astype(float)
def loss(P, h, a):
    i, c = np.arange(len(h)), np.minimum(h, 9) * 10 + np.minimum(a, 9); return np.stack([-np.log((P @ R)[i, np.where(h > a, 0, np.where(h == a, 1, 2))]), -np.log(P[i, c]), -np.log((P @ Gt)[i, np.minimum(h + a, 7)]), -np.log((P @ CRS)[i, CLS[c]])], 1)
def learn(P, c, S, w, ridge=20.0):
    v = np.zeros(S.shape[1]); obs = w @ S[c]
    for _ in range(60):
        q = P * np.exp(S @ v); q /= q.sum(1, keepdims=True); m = q @ S; H = (S * (w @ q)[:, None]).T @ S - (m * w[:, None]).T @ m
        s = np.linalg.solve(H + ridge * np.eye(len(v)), obs - w @ m - ridge * v); v += s
        if np.abs(s).max() < 1e-10: return v
    raise SystemExit("没有学出来")
def reshape(P, v):
    q = P * np.exp(S @ v); before, after = P @ TOT.T, q @ TOT.T; return q * ((before / np.maximum(after, 1e-300)) @ TOT)
def level(P, v, on):
    q = P * np.exp(eq * v * on[:, None]); return q / q.sum(1, keepdims=True)
K = np.load(sys.argv[5]); Y3 = np.load(sys.argv[6]); TH, TA, OK = Y3["h"].astype(int), Y3["a"].astype(int), Y3["ok"]; two = K["tie"] == 2
raw = T["truth"].astype(int).reshape(-1, 2); LH, LA, LOK = (raw[:, 0], raw[:, 1], np.ones(n, bool)) if RAW else (TH, TA, OK)
TR = np.empty(2 * n); TR[0::2], TR[1::2] = LH, LA; L1 = league[0::2]; kind = np.array([competition_kind(c) for c in T["competition"].astype(str)], dtype=object)
assert ((kind == "league") == L1).all(); KINDS = ("cup", "uefa", "national", "other"); keep, res = [], []
for p in sorted(walk.glob("*.npz")):
    if not sys.argv[9] <= p.stem <= sys.argv[10]: continue
    z = np.load(p); off = np.full((n, 2), np.nan); off[z["take"]] = z["offset"]; off = off.ravel(); rho = float(z["shape"][1]); test = z["take"][z["new"]]; test = test[OK[test]]
    at0 = np.datetime64(p.stem + "-01").astype("datetime64[D]").astype(int); past = (day < at0)[side]; w2 = (2.0 ** (-(at0 - day) / 730.0))[side]; intest = np.isin(side, test); got = {}
    for want in (True, False):
        new = off.copy(); tr, te = past & np.isfinite(off) & (league == want) & LOK[side], intest & (league == want)
        b_ = newton(x[tr], TR[tr], w2[tr], off[tr], np.r_[np.zeros(fc), np.full(k - fc, -6.0)], np.full(k, 6.0), np.full(k, 1.0)); new[tr] += x[tr] @ b_; new[te] += x[te] @ b_
        r = np.where(tr[0::2])[0]; c = np.minimum(LH[r], 9) * 10 + np.minimum(LA[r], 9); w = w2[2 * r]; Q = grids(new[2 * r], new[2 * r + 1], rho); t = test[L1[test] == want]; P0 = grids(new[2 * t], new[2 * t + 1], rho)
        if want: v = learn(Q, c, D2, w); q = P0 * np.exp(D2 @ v); draft = four = q / q.sum(1, keepdims=True); got["联赛"] = np.round(v, 3).tolist()
        else:
            v = learn(Q[two[r]], c[two[r]], D, w[two[r]]); draft = level(P0, v[0], two[t]); four, Q4 = P0.copy(), Q.copy(); got["第二场（草稿）"] = round(float(v[0]), 3)
            for name in KINDS:
                pick, g = kind[r] == name, kind[t] == name
                f = learn(Q[pick] * TOT[tot[c[pick]]], c[pick], S, w[pick]); Q4[pick] = reshape(Q[pick], f); four[g] = reshape(P0[g], f); got[name] = np.round(f, 3).tolist()
            v = learn(Q4[two[r]], c[two[r]], D, w[two[r]]); four = level(four, v[0], two[t]); got["第二场"] = round(float(v[0]), 3)
        base = loss(P0, TH[t], TA[t]); res.append(np.stack([loss(q, TH[t], TA[t]) - base for q in (draft, four)], 1)); wide = np.abs(gap) >= 3
        keep.append(np.column_stack([t, P0[:, eq].sum(1), draft[:, eq].sum(1), four[:, eq].sum(1), P0[:, wide].sum(1), four[:, wide].sum(1), (draft @ R).argmax(1) != (P0 @ R).argmax(1), (four @ R).argmax(1) != (P0 @ R).argmax(1), np.abs(four @ R - P0 @ R).max(1), (P0 @ CRS).argmax(1) != (four @ CRS).argmax(1)]))
    say(p.stem, len(test), "场", got, round(time.time() - t0), "秒")
Z = np.vstack(keep); idx = Z[:, 0].astype(int); d = np.concatenate(res); wk = day[idx] // 7; L = L1[idx]; kd = kind[idx]; tw = two[idx]; h, a = TH[idx], TA[idx]
def ci(v, m):
    u, i = np.unique(wk[m], return_inverse=True); s = np.bincount(i, v[m]); c = np.bincount(i); g = np.random.default_rng(7).integers(0, len(u), (3000, len(u))); q = s[g].sum(1) / c[g].sum(1); return f"{100 * v[m].mean():+.3f}（{100 * np.quantile(q, .025):+.3f}, {100 * np.quantile(q, .975):+.3f}）"
groups = [("全部", np.ones(len(L), bool)), ("联赛", L), ("非联赛", ~L), ("国内杯赛", kd == "cup"), ("欧战", kd == "uefa"), ("国家队", kd == "national"), ("别的", kd == "other"), ("第二场（头一场分了胜负）", tw & ~L)]
for name, v in (("草稿三个数，减原样", d[:, 0]), ("收了附四，减原样", d[:, 1]), ("附四减草稿", d[:, 1] - d[:, 0])):
    for g, m in groups: say(f"{name}｜{g} {int(m.sum())} 场｜胜平负 {ci(v[:, 0], m)}｜比分（31 格） {ci(v[:, 3], m)}｜比分（一百格） {ci(v[:, 1], m)}｜总进球 {ci(v[:, 2], m)}")
for g, m in groups:
    say(f"{g} {int(m.sum())} 场｜平局 真 {100 * (h == a)[m].mean():.2f} 原样 {100 * Z[m, 1].mean():.2f} 草稿 {100 * Z[m, 2].mean():.2f} 附四 {100 * Z[m, 3].mean():.2f}｜差三个以上 真 {100 * (np.abs(h - a) >= 3)[m].mean():.2f} 原样 {100 * Z[m, 4].mean():.2f} 附四 {100 * Z[m, 5].mean():.2f}｜首选变了 草稿 {int(Z[m, 6].sum())} 附四 {int(Z[m, 7].sum())}｜胜平负动得最多 {100 * Z[m, 8].max():.2f} 个点、平均 {100 * Z[m, 8].mean():.2f}｜首选比分变了 {int(Z[m, 9].sum())}")
np.savez_compressed(sys.argv[7], idx=idx, d=d, z=Z)
