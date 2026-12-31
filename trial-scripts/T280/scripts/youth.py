"""青年、女子国家队的赛事，放宽了准不准。用法：youth.py <rows_y.pkl> <groups/walk> <起月> <止月> <宽,…>。每月 1 号截一次，猜当月；拉开程度用全库那一月的。"""
import pickle, sys
from collections import Counter, defaultdict
import numpy as np, pandas as pd
from zucai.predict.derive import crs
from zucai.predict.goal_pricing import model as B
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
src, walk, first, last, widths = sys.argv[1:6]; widths = [float(w) for w in widths.split(",")]; assert last < "2025-08"
rows, added, own = pickle.load(open(src, "rb")); base = read_version_parameters("t164-pre").parameters
loss = defaultdict(list); keys = []; hit = Counter(); spread = []
def label(h, a): return "h" if h > a else "d" if h == a else "a"
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); past = [r for r in rows if r["available_utc"] < at]; todo = [r for r in rows if at <= r["kickoff_utc"] < end]
    if not todo: continue
    data = B.prepare(past, at); shape = np.load(f"{walk}/{at:%Y-%m}.npz")["shape"]
    keys += [(r["league"], competition_kind(r["league"]) == "national", at.strftime("%Y-%m"), pd.Timestamp(r["kickoff_utc"]).isocalendar()[:2]) for r in todo]
    for w in widths:
        m = B.fit(data, at, B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=w, season_discount=1.0, coach_discount=1.0, level_sd=0.5, home_sd=0.1, open_sd=0.1))
        for r in todo:
            level, _, _, logs = _current_baseline(m, r); g = B.score_matrix(*np.exp(logs), league_mean=np.exp(level), dispersion=shape[0], rho=shape[1])
            h, a = int(r["home_goals"]), int(r["away_goals"]); p = dict(h=np.tril(g, -1).sum(), d=np.trace(g), a=np.triu(g, 1).sum()); t = label(h, a)
            n = g.shape[0]; ok = lambda i, j: (max(i, j) <= 5 and min(i, j) <= 2) or i == j == 3
            if h < n and a < n and ok(h, a): q = g[h, a]
            else: q = sum(g[i, j] for i in range(n) for j in range(n) if label(i, j) == t and not ok(i, j))
            loss[w].append((-np.log(p[t]), -np.log(max(q, 1e-12)), max(p, key=p.get) == t))
arr = {w: np.array(v, float) for w, v in loss.items()}; nat = np.array([k[1] for k in keys]); weeks = np.array([hash(k[3]) for k in keys]); names = np.array([k[0] for k in keys])
def show(tag, take):
    if not take.any(): return
    for w in widths[1:]:
        d = 100 * (arr[w] - arr[widths[0]])[take, :2]; u, inv = np.unique(weeks[take], return_inverse=True); s = np.zeros((len(u), 2)); np.add.at(s, inv, d); c = np.bincount(inv)
        rng = np.random.default_rng(3301); pick = rng.integers(0, len(u), (2000, len(u))); boot = s[pick].sum(1) / c[pick].sum(1)[:, None]; lo, hi = np.percentile(boot, [2.5, 97.5], axis=0)
        print(f"{tag} {take.sum()} 场 宽 {w}：胜平负 {d[:,0].mean():+.2f} ({lo[0]:+.2f}, {hi[0]:+.2f}) | 比分 {d[:,1].mean():+.2f} ({lo[1]:+.2f}, {hi[1]:+.2f}) | 首选 {int(arr[widths[0]][take,2].sum())}→{int(arr[w][take,2].sum())}")
show("成年男子国家队", nat); show("青年、女子", ~nat)
women = np.isin(names, ["奥运女足", "女亚洲杯", "女东亚锦", "亚运女足"]); show("  女子", women & ~nat); show("  青年", ~women & ~nat)
for n, c in Counter(names[~nat]).most_common(): show("  " + n, names == n)
