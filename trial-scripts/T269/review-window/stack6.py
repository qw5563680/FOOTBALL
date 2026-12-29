"""T269 审查窗口的量法（12-30）：a、b 两种学法，出预测时照旧再拉一遍，还是不拉；另试「底先拉开、学和用都用它」。

表是 asof.py 出的（每队每场一行的近况、动力），底是 base_q268.py 出的（31 个月，每月 1 号用当时已知的比赛重学）。
考 2024-01 到 2025-07 逐月，只用 2025-07-28 以前的比赛；训练行用同一份底（见过赛果的那种，和程序一样）。
现在 = 学的时候底没拉开，出预测整个再拉；不拉 = 学法一样，出预测拉开取 1；底先拉开 = 底先照里层拉开，学和用都用它，上面不再拉。
用法（在装了 T268 参考改法的树里跑，PYTHONPATH=src）：
  stack6.py <放 asof.npz、base_q268.pkl 的目录> <第几份> <共几份> <输出> <month 近况按当月 1 号算 | week 按当周周一算>"""
import pickle, sys, time, warnings
from math import lgamma

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from zucai.predict.goal_pricing.model import score_matrix
from zucai.predict.goal_pricing.t157_model import _fit_correction

warnings.filterwarnings("ignore")
home, part, parts, out, clock = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
A = dict(np.load(f"{home}/asof.npz", allow_pickle=True))
BASE = pickle.load(open(f"{home}/base_q268.pkl", "rb"))
assert (BASE.pop("ids") == A["ids"]).all()
L, meta = A["league"].astype(bool), A["meta"]
n = len(L)
ko = np.repeat(np.array([pd.Timestamp(x[2]).tz_convert(None) for x in meta], dtype="datetime64[ns]"), 2)
goals = np.array([(x[3], x[4]) for x in meta], float)
truth = goals.ravel()


def spread_out(B):
    """一份底摊成整表：赛事水平（不含主场）、两队强弱、底子。"""
    rows, X = np.column_stack((2 * B["order"], 2 * B["order"] + 1)).ravel(), {}
    for name in ("base", "strength", "offset"):
        X[name] = np.full(n, np.nan)
        X[name][rows] = B[name]
    X["level"] = np.repeat(X["base"][1::2], 2)
    return X


def columns(opponent, families, stage):
    """训练行的近况按开球那一刻，考试行按 clock 那一刻。"""
    keep = [k for block in range(3) for f in families for k in range(16 * block + 8 * f, 16 * block + 8 * f + 8)]
    width = {0: 5, 1: 11, 2: A["context"].shape[1] - 4, 3: A["context"].shape[1]}[stage]
    train = np.column_stack((A[f"form{opponent}"][:, keep], A["context"][:, :width])).astype(np.float32)
    exam, rows = train.copy(), np.column_stack((2 * A["test"], 2 * A["test"] + 1)).ravel()
    exam[rows] = np.column_stack((A[f"form{opponent}_{clock}"][:, keep], A[f"context_{clock}"][:, :width]))
    return train, exam, 8 * len(families)


K, LF = np.arange(10), np.array([lgamma(i + 1) for i in range(10)])
CELLS = [(a, b) for a in range(6) for b in range(6) if (a > b and b <= 2) or (b > a and a <= 2) or (a == b and a <= 3)]
inside = np.zeros((10, 10), bool)
for a, b in CELLS:
    inside[a, b] = True


def losses(rate, level, d, rho, g):
    """每场：胜平负、比分 31 格、总进球 0–7+ 的对数损失，主胜、平的概率，猜的总进球；和一批比分表。"""
    r = level + d * (rate - level)
    h, a = np.exp(r[:, 0]), np.exp(r[:, 1])
    q = np.clip(rho, -0.999 / np.maximum(h, a), 0.999 / np.maximum(1.0, h * a))
    J = (K * r[:, :1] - LF)[:, :, None] + (K * r[:, 1:] - LF)[:, None, :]
    J[:, 0, 0] += np.log1p(-h * a * q)
    J[:, 0, 1] += np.log1p(h * q)
    J[:, 1, 0] += np.log1p(a * q)
    J[:, 1, 1] += np.log1p(-q)
    P = np.exp(J - J.max((1, 2), keepdims=True))
    P /= P.sum((1, 2), keepdims=True)
    win, draw = np.tril(P, -1).sum((1, 2)), np.trace(P, axis1=1, axis2=2)
    y, z, i = g[:, 0].astype(int), g[:, 1].astype(int), np.arange(len(g))
    had, T = np.where(y > z, win, np.where(y == z, draw, 1 - win - draw)), np.zeros((len(g), 8))
    for u in range(10):
        for v in range(10):
            T[:, min(u + v, 7)] += P[:, u, v]
    crs, O = np.empty(len(g)), P * ~inside
    for j in range(len(g)):
        if y[j] < 10 and z[j] < 10 and inside[y[j], z[j]]:
            crs[j] = P[j, y[j], z[j]]
        else:
            crs[j] = np.tril(O[j], -1).sum() if y[j] > z[j] else np.trace(O[j]) if y[j] == z[j] else np.triu(O[j], 1).sum()
    total = (K[:, None] * P).sum((1, 2)) + (K * P).sum((1, 2))
    return np.column_stack((-np.log(had), -np.log(crs), -np.log(T[i, np.minimum(y + z, 7)]), win, draw, total)), P


one = losses(np.log([[1.7, 0.9]]), np.log([[1.3, 1.3]]), 1.25, 0.05, np.array([[1, 0]]))[1][0]
assert np.abs(one - score_matrix(1.7, 0.9, league_mean=1.3, dispersion=1.25, rho=0.05)).max() < 1e-12  # 和程序自己的比分表一样
SETS = {"没有近况": (0, [], 0), "该进球近况": (0, [1], 0), "全带上": (1, [0, 1], 3)}
feats, res = {k: columns(*v) for k, v in SETS.items()}, []
with threadpool_limits(limits=1):
    for i, M in enumerate(pd.date_range("2024-01-01", "2025-07-01", freq="MS")):
        if i % parts != part:
            continue
        t, B = time.time(), BASE[str(M)[:10]]
        X, lo, hi = spread_out(B), np.datetime64(M), np.datetime64(M + pd.offsets.MonthBegin(1))
        test, before = (ko >= lo) & (ko < hi), (ko < lo) & np.isfinite(X["offset"])
        W = np.exp2(-((lo - ko) / np.timedelta64(1, "D")) / 730)
        g, (d, rho), level = goals[test[::2]], B["spread"], X["level"][test].reshape(-1, 2)
        starts = {"b": X["offset"], "f": X["level"] + d * (X["offset"] - X["level"]), "a": X["base"], "g": X["level"] + d * (X["base"] - X["level"])}
        row = dict(month=str(M)[:7], rows=np.flatnonzero(test[::2]), league=L[test][::2], spread=(d, rho), slope={})
        score = lambda name, rate, d: row.update({name: losses(rate[test].reshape(-1, 2), level, d, rho, g)[0].astype(np.float32)})
        score("里层自己报的", X["offset"], d)
        score("里层不拉开", X["offset"], 1)
        for name, (train, exam, bound) in feats.items():
            rates = {k: np.full(n, np.nan) for k in starts}
            for league in (True, False):
                a, b = before & (L == league), test & (L == league)
                for k, start in starts.items():
                    variant = "t157-b" if k in "bf" else "t157-a"
                    if variant == "t157-a" and name == "没有近况":
                        continue
                    fit = _fit_correction(train[a].astype(float), truth[a], W[a], start[a], X["strength"][a], A["shortage"][a], variant=variant, league=league, ratio_columns=bound, form_columns=2 * bound)
                    rates[k][b] = start[b] + fit.changes(exam[b], X["strength"][b], A["shortage"][b])
                    row["slope"][name, k, league] = (fit.intercept, fit.reference, fit.shortage_bonus)
            score(f"{name}｜b 现在", rates["b"], d)
            score(f"{name}｜d 不拉", rates["b"], 1)
            score(f"{name}｜f 底先拉开", rates["f"], 1)
            if name != "没有近况":
                score(f"{name}｜a 现在", rates["a"], d)
                score(f"{name}｜e a不拉", rates["a"], 1)
                score(f"{name}｜g a底先拉开", rates["g"], 1)
        res.append(row)
        pickle.dump(res, open(out, "wb"))
        print(row["month"], int(test.sum() // 2), "拉开", round(float(d), 3), round(time.time() - t), "秒", flush=True)
