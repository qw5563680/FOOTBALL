"""国家队放开差距以后，过一遍外面那一层再比：照程序的学法（底数＝当月 1 号那份模型自己的数），两个候选、最后整体拉开和不拉开、国家队自己学拉开和一起拉开。
只考 2024-01 到 2025-07，逐月重学、只考下一个月。只学、只考「不是联赛」那一半（联赛那一半碰不到）。球员那几列没放（国家队的比赛基本查不到）。
「分」＝国家队自己学一份修正；「加」＝国家队的强弱另有一个系数（只有甲候选有强弱系数）。
用法：outer280.py <table.npz> <groups/walk 目录> <walk0.pkl> <groups/w2.py> <出口.pkl> <队宽,…>"""
import pickle, sys, time
from pathlib import Path
import numpy as np
from zucai.predict.derive import crs, had
from zucai.predict.goal_pricing.model import score_matrix
from zucai.predict.goal_pricing.replay import _score_label
t0 = time.time(); say = lambda *a: print(*a, flush=True)
T = np.load(sys.argv[1]); walk = Path(sys.argv[2]); N = pickle.load(open(sys.argv[3], "rb")); widths = [float(x) for x in sys.argv[6].split(",")]
src = Path(sys.argv[4]).read_text(encoding="utf-8"); a, b = src.index("def newton("), src.index("LF = {"); exec(src[a:b])
day = T["day"].astype("datetime64[D]").astype(int); n = len(day); side = np.repeat(np.arange(n), 2); truth = T["truth"].astype(float); out = ~T["league"].astype(bool)
context = np.where(T["reference"][:, None], 0.0, T["context"].astype(float)); x = np.column_stack((T["form"].astype(float), context)); k = x.shape[1]; at_id = {m: i for i, m in enumerate(T["match"].astype(str))}
LF = {(h, a): _score_label(h, a) for h in range(25) for a in range(25)}
def price(rates, level, disp, rho, i):
    m = score_matrix(*np.exp(np.clip(rates, -40, 35)), league_mean=np.exp(level), dispersion=disp, rho=rho); h, a = int(truth[2 * i]), int(truth[2 * i + 1]); w = had(m); y = "h" if h > a else "d" if h == a else "a"
    return -np.log(max(w[y], 1e-15)), -np.log(max(crs(m)[LF[h, a]], 1e-15)), max(w, key=w.get) == y, w["h"], w["d"], w["a"]
result, order = {}, []
for month in [m for m in sorted({m for _, m in N}) if "2024-01" <= m <= "2025-07"]:
    z = np.load(walk / f"{month}.npz"); at0 = np.datetime64(month + "-01").astype("datetime64[D]").astype(int); whole = tuple(map(float, z["shape"])); test = z["take"][z["new"]]; test = test[out[2 * test]]; order.extend(test.tolist())
    for width in widths:
        v = {key: np.full((n, 2), np.nan) for key in ("base", "strength", "offset")}
        for key in v: v[key][z["take"]] = z[key]
        level = np.full(n, np.nan); level[z["take"]] = z["level"]; w = N[width, month]; nat = np.array([at_id.get(i, -1) for i in w["ids"]]); ok = nat >= 0
        for key in v: v[key][nat[ok]] = w[key][ok]
        level[nat[ok]] = w["level"][ok]; national = np.zeros(n, bool); national[nat[ok]] = True; base, strength, offset = (v[key].ravel() for key in ("base", "strength", "offset"))
        past = (day < at0)[side] & np.isfinite(offset) & out; at = (2.0 ** (-(at0 - day) / 730.0))[side]; te = np.isin(side, test); ones = np.ones((2 * n, 1)); lo, hi = np.r_[np.zeros(32), np.full(k - 32, -6.0)], np.full(k, 6.0)
        rates, ns = {}, national[side]; ns = ns | np.isin(side, test[national[test]])
        def learn(columns, start, low, high, ridge, groups):
            new = start.copy(); last = []
            for g in groups:
                b = newton(columns[past & g], truth[past & g], at[past & g], start[past & g], low, high, ridge); new[te & g] += columns[te & g] @ b; last.append(round(float(b[-1]), 3))
            return new, last
        every = [np.ones(2 * n, bool)]; apart = [ns, ~ns]; la, ha, ra = np.r_[lo, -3, 0], np.r_[hi, 3, 60], np.r_[np.ones(k), 0, 0]; xa = np.column_stack((x, ones, np.nan_to_num(strength))); xb = np.column_stack((xa, np.where(ns, np.nan_to_num(strength), 0)))
        rates["乙"], _ = learn(x, offset, lo, hi, np.ones(k), every); rates["乙分"], _ = learn(x, offset, lo, hi, np.ones(k), apart)
        rates["甲"], ref = learn(xa, base, la, ha, ra, every); rates["甲分"], ref2 = learn(xa, base, la, ha, ra, apart); rates["甲加"], ref3 = learn(xb, base, np.r_[la, -60], np.r_[ha, 60], np.r_[ra, 0], every); ref = (ref, ref2, ref3)
        for i in test:
            for name, r in rates.items():
                pair = r[[2 * i, 2 * i + 1]]; own = w["shape"] if national[i] else whole
                for how, shape in (("不拉", (1.0, whole[1])), ("不拉自己rho", (1.0, own[1]))):
                    result.setdefault((name, width, how), []).append(price(pair, level[i], *shape, i))
        if width == widths[0]: result.setdefault("national", []).extend(national[test].tolist())
        say(month, width, len(test), "国家队", int(national[test].sum()), "甲的强弱系数", ref, round(time.time() - t0), "秒")
    pickle.dump(dict(idx=order, res=result), open(sys.argv[5], "wb"))
say("完", round(time.time() - t0))
