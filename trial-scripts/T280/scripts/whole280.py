"""真程序（全库一起学）装上「国家队另放宽」以后：花多少秒、学几轮，和单独学国家队量出来的差多少，俱乐部动多少。用法：whole280.py <库> <walk.pkl> <月首日> <宽,…>"""
import pickle, sys, time
import numpy as np, pandas as pd
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, model as B
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.same_level_form import between_national_sides
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
from pathlib import Path
db, walk, day, widths = sys.argv[1:5]; assert day < "2025-08"; at = utc(day + "T00:00:00Z"); month = day[:7]; t0 = time.time()
c = history.load_corpus(Path(db), date_late=True); base = read_version_parameters("t164-pre").parameters
last = pd.Timestamp(at) + pd.DateOffset(months=1); rows = full_history(c, last, neutral_venues=NeutralVenues.read(), captured_training_only=False)
past = [r for r in rows if r["available_utc"] < at]; todo = [r for r in rows if at <= r["kickoff_utc"] < last]; print("读", round(time.time() - t0), "秒；训练", len(past), "场，当月", len(todo), "场", flush=True)
W = pickle.load(open(walk, "rb")); data = B.prepare(past, at); seen = {}
for w in map(float, widths.split(",")):
    steps = []; best = []
    for _ in range(3):
        t = time.time(); m = B.fit(data, at, B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, season_discount=1.0, coach_discount=1.0, level_sd=0.5, home_sd=0.1, open_sd=0.1, national_sd=w), on_strength_iterations=steps.append); best.append(time.time() - t)
    seen[w] = np.array([_current_baseline(m, r)[3] for r in todo]); print(f"宽 {w}：学一遍 {min(best):.2f} 秒（三遍取快的），强弱那一步 {steps[-1]} 轮，拉开 {m.dispersion:.4f} rho {m.rho:.4f}", flush=True)
nat = np.array([between_national_sides(r["league"]) for r in todo]); ids = [r["match_id"] for r in todo]; ws = sorted(seen)
for w in ws[1:]:
    d = np.abs(seen[w] - seen[ws[0]]); print(f"宽 {w} 比 {ws[0]}：国家队 {nat.sum()} 场，预期进球（取对数）最多动 {d[nat].max() if nat.any() else 0:.3f}；别的 {(~nat).sum()} 场最多动 {d[~nat].max():.5f}、平均 {d[~nat].mean():.6f}")
for w in ws:
    k = (w or 0.3, month)
    if k not in W: continue
    at_ = {i: n for n, i in enumerate(W[k]["ids"])}; take = [n for n, i in enumerate(ids) if i in at_ and nat[n]]
    d = np.abs(seen[w][take] - np.array([W[k]["offset"][at_[ids[n]]] for n in take])); print(f"和单独学国家队的脚本比，宽 {w}：{len(take)} 场，最多差 {d.max():.4f}、平均 {d.mean():.4f}")
print("完", round(time.time() - t0))
