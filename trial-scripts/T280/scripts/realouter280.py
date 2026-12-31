"""真程序（全库一起学，每月 1 号截一次、猜当月）装上「国家队另放宽」，再照程序的学法过一遍外面那一层，两个候选各准多少。
外面那一层的列取自 table.npz；只学、只考「不是联赛」那一半（联赛那一半碰不到）；最后整体拉开已经关掉（T269）。只用 2025-08 以前。
用法：realouter280.py <库> <table.npz> <groups/w2.py> <起月> <止月> <宽,…> <出口.pkl>"""
import pickle, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from zucai.predict.derive import crs, had
from zucai.predict.goal_pricing import history, model as B
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _score_label
from zucai.predict.goal_pricing.same_level_form import between_national_sides
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, table, helper, first, last, widths, out = sys.argv[1:8]; assert last < "2025-08"; widths = [float(w) for w in widths.split(",")]; t0 = time.time(); say = lambda *a: print(*a, flush=True)
src = Path(helper).read_text(encoding="utf-8"); a, b = src.index("def newton("), src.index("LF = {"); exec(src[a:b])
T = np.load(table); n = len(T["match"]); at_id = {m: i for i, m in enumerate(T["match"].astype(str))}; day = T["day"].astype("datetime64[D]").astype(int); side = np.repeat(np.arange(n), 2); truth = T["truth"].astype(float); cup = ~T["league"].astype(bool)[::2]
assert (T["league"].astype(bool)[::2] == T["league"].astype(bool)[1::2]).all()
x = np.column_stack((T["form"].astype(float), np.where(T["reference"][:, None], 0.0, T["context"].astype(float)))); k = x.shape[1]
base = read_version_parameters("t164-pre").parameters; c = history.load_corpus(Path(db), date_late=True)
rows = full_history(c, pd.Timestamp("2025-08-01T00:00Z"), neutral_venues=NeutralVenues.read(), captured_training_only=False); kept = [(r, at_id.get(r["match_id"], -1)) for r in rows]; kept = [(r, i) for r, i in kept if i >= 0 and cup[i]]
say("读", round(time.time() - t0), len(rows), "表里不是联赛的", int(cup.sum()), "对得上的", len(kept))
LF = {(h, a): _score_label(h, a) for h in range(25) for a in range(25)}; national = np.zeros(n, bool)
for r, i in kept: national[i] = between_national_sides(r["league"])
def price(rates, level, rho, i):
    m = B.score_matrix(*np.exp(np.clip(rates, -40, 35)), league_mean=np.exp(level), dispersion=1.0, rho=rho); h, a = int(truth[2 * i]), int(truth[2 * i + 1]); w = had(m); y = "h" if h > a else "d" if h == a else "a"
    return -np.log(max(w[y], 1e-15)), -np.log(max(crs(m)[LF[h, a]], 1e-15)), max(w, key=w.get) == y, w["h"], w["d"], w["a"]
result, order, ground = {}, [], {}
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); at0 = at.tz_localize(None).to_datetime64().astype("datetime64[D]").astype(int); data = B.prepare([r for r in rows if r["available_utc"] < at], at)
    past = [(r, i) for r, i in kept if r["available_utc"] < at]; test = [(r, i) for r, i in kept if at <= r["kickoff_utc"] < end]; order += [i for _, i in test]; pi = np.array([i for _, i in past]); pr = np.stack((2 * pi, 2 * pi + 1), 1).ravel()
    weight = (2.0 ** (-(at0 - day[pi]) / 730.0)).repeat(2); lo, hi = np.r_[np.zeros(32), np.full(k - 32, -6.0)], np.full(k, 6.0)
    for w in widths:
        m = B.fit(data, at, B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, season_discount=1.0, coach_discount=1.0, level_sd=0.5, home_sd=0.1, open_sd=0.1, national_sd=w))
        ground[f"{at:%Y-%m}", w] = ({l: (float(m.home_advantage[j]), float(m.log_league_rates[j])) for l, j in m.league_index.items() if between_national_sides(l)}, float(m.fallback_home_advantage), float(m.dispersion), float(m.rho))
        level, comp, strength, offset = (np.full(s, np.nan) for s in (n, 2 * n, 2 * n, 2 * n))
        for r, i in past + test:
            l, b0, s0, o0 = _current_baseline(m, r); level[i] = l; comp[2 * i : 2 * i + 2] = b0; strength[2 * i : 2 * i + 2] = s0; offset[2 * i : 2 * i + 2] = o0
        te = np.array([i for _, i in test]); tr = np.stack((2 * te, 2 * te + 1), 1).ravel(); ones = np.ones((len(pr), 1)); rates = {"里面": offset}
        b = newton(x[pr], truth[pr], weight, offset[pr], lo, hi, np.ones(k)); new = offset.copy(); new[tr] += x[tr] @ b; rates["乙"] = new
        xa = np.column_stack((x[pr], ones, strength[pr])); b = newton(xa, truth[pr], weight, comp[pr], np.r_[lo, -3, 0], np.r_[hi, 3, 60], np.r_[np.ones(k), 0, 0]); new = comp.copy(); new[tr] += np.column_stack((x[tr], np.ones((len(tr), 1)), strength[tr])) @ b; rates["甲"] = new
        for i in te:
            for name, r in rates.items(): result.setdefault((name, w, "不拉"), []).append(price(r[[2 * i, 2 * i + 1]], level[i], m.rho, i))
        if w == widths[0]: result.setdefault("national", []).extend(national[te].tolist())
        say(f"{at:%Y-%m}", w, "学", len(past), "考", len(te), "国家队", int(national[te].sum()), "甲的强弱系数", round(float(b[-1]), 3), round(time.time() - t0), "秒")
    pickle.dump(dict(idx=order, res=result, ground=ground), open(out, "wb"))
say("完", round(time.time() - t0))
