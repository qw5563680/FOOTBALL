"""真程序（全库一起学，每月 1 号截一次、猜当月）装上「国家队另放宽」，里面那一层准多少。用法：real280.py <库> <起月> <止月> <宽,…> <出口.pkl>。只用 2025-08 以前。"""
import pickle, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from zucai.predict.goal_pricing import history, model as B
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.same_level_form import between_national_sides, competition_kind
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, first, last, widths, out = sys.argv[1:6]; assert last < "2025-08"; widths = [float(w) for w in widths.split(",")]; t0 = time.time()
base = read_version_parameters("t164-pre").parameters; c = history.load_corpus(Path(db), date_late=True)
rows = full_history(c, pd.Timestamp("2025-08-01T00:00Z"), neutral_venues=NeutralVenues.read(), captured_training_only=False); print("读", round(time.time() - t0), len(rows), flush=True)
def label(h, a): return "h" if h > a else "d" if h == a else "a"
ok = lambda i, j: (max(i, j) <= 5 and min(i, j) <= 2) or i == j == 3
def loss(g, h, a):
    n = g.shape[0]; p = dict(h=np.tril(g, -1).sum(), d=np.trace(g), a=np.triu(g, 1).sum()); t = label(h, a)
    q = g[h, a] if h < n and a < n and ok(h, a) else sum(g[i, j] for i in range(n) for j in range(n) if label(i, j) == t and not ok(i, j))
    return -np.log(p[t]), -np.log(max(q, 1e-12)), max(p, key=p.get) == t, p["h"], p["d"], p["a"], h - a
info, res, logs = [], {w: [] for w in widths}, {w: [] for w in widths}; clock = {w: 0.0 for w in widths}
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); past = [r for r in rows if r["available_utc"] < at]; todo = [r for r in rows if at <= r["kickoff_utc"] < end]; data = B.prepare(past, at)
    info += [(r["match_id"], r["league"], between_national_sides(r["league"]), competition_kind(r["league"]), f"{at:%Y-%m}", pd.Timestamp(r["kickoff_utc"]).strftime("%G-%V")) for r in todo]
    for w in widths:
        t = time.time(); m = B.fit(data, at, B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, season_discount=1.0, coach_discount=1.0, level_sd=0.5, home_sd=0.1, open_sd=0.1, national_sd=w)); clock[w] += time.time() - t
        for r in todo:
            level, _, _, l = _current_baseline(m, r); logs[w].append(l); res[w].append(loss(B.score_matrix(*np.exp(l), league_mean=np.exp(level), dispersion=m.dispersion, rho=m.rho), int(r["home_goals"]), int(r["away_goals"])))
    print(at.date(), len(past), len(todo), {w: round(v) for w, v in clock.items()}, round(time.time() - t0), flush=True)
pickle.dump((info, {w: np.array(v, float) for w, v in res.items()}, {w: np.array(v) for w, v in logs.items()}), open(out, "wb")); print("完", round(time.time() - t0))
