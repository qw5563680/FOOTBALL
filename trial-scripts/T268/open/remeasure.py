"""T268 装上以后，几个起点再量一遍（单子「怎么交」最后一条）：一次只动一样，别的用默认的。只看长期实力那一层，每月 1 号截一次、猜当月；只读，断网，只看 2025-08 以前。
用法：remeasure.py <还原出来的库文件> <出口.jsonl> <年-月>[,…]    （PYTHONPATH＝装了 T268 的程序的 src；31 个月 ≈ 20 分钟，内存 ≈ 4 GB）
汇总：sum.py <出口.jsonl> 底=起点 ；「全部」那一行去掉女子东亚锦标赛再看：sum.py … 去掉=女东亚锦"""
import json, math, sys, time
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from zucai.predict.derive import crs, had, ttg
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.replay import Replay, _score_label
from zucai.predict.goal_pricing.same_level_form import competition_kind
db, out, months = sys.argv[1:4]
t = time.time(); corpus = load_corpus(Path(db)); params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
start_values = M.LevelParameters(**{f: getattr(params, f) for f in ("half_life_days", "mix", "shrink", "season_discount", "coach_discount")})
print("读好", round(time.time() - t), "秒", start_values, flush=True); replay = Replay(corpus); sink = open(out, "w", encoding="utf-8")
VARIANTS = {"起点": start_values}
for field, values in (("home_sd", (0.05, 0.1, 0.2)), ("level_sd", (0.3, 0.5, 0.9)), ("open_sd", (0.05, 0.1, 0.15))):
    for value in values:
        if value != getattr(start_values, field): VARIANTS[f"{field[:-3]}{value:g}"] = replace(start_values, **{field: value})
for name in months.split(","):
    start = pd.Timestamp(name + "-01T00:00:00Z"); stop = min(start + pd.DateOffset(months=1), pd.Timestamp("2025-08-01T00:00:00Z")); t = time.time()
    games = [r for r in corpus.matches(start, stop) if r["kickoff_utc"] < stop]; data, targets, _ = replay.prepared(start, games)
    fits = {key: M.fit(data, start, p) for key, p in VARIANTS.items()}
    for r, target in zip(games, targets, strict=True):
        goals = int(r["home_goals"]), int(r["away_goals"]); real = "h" if goals[0] > goals[1] else "a" if goals[0] < goals[1] else "d"
        row = dict(id=r["match_id"], league=r["league"], kind=competition_kind(r["league"]), at=r["kickoff_utc"].isoformat(), goals=goals, m={})
        for key, fit in fits.items():
            grid = np.asarray(fit.predict_score_matrix(target)); n = np.arange(grid.shape[0]); m = np.arange(grid.shape[1]); T = ttg(grid)
            row["m"][key] = [round(-math.log(max(1e-15, had(grid)[real])), 5), round(-math.log(max(1e-15, crs(grid)[_score_label(*goals)])), 5), round(-math.log(max(1e-15, list(T.values())[min(sum(goals), 7)])), 5), round(float(grid.sum(1) @ n), 4), round(float(grid.sum(0) @ m), 4)]
        sink.write(json.dumps(row, ensure_ascii=False) + "\n")
    sink.flush(); print(name, len(games), "场", round(time.time() - t), "秒", flush=True)
print("用到截点以后的行", replay.used_after_cutoff)
