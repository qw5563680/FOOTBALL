"""模型猜的总进球有没有整个偏高偏低：每月 1 号截一次、往后猜当月，只看长期实力那一层（正式模型的参数）。只读，断网，只看 2025-08 以前。
用法：bias.py <库文件> <出口.jsonl> <年-月>[,…]    （PYTHONPATH=主干的 src）
现在＝正式参数（进球和「挣来的进球」各一半）；只看进球＝mix 0；只看挣来＝mix 1。"""
import json, sys, time
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.replay import Replay
from zucai.predict.goal_pricing.same_level_form import competition_kind
db, out, months = sys.argv[1:4]
t = time.time(); corpus = load_corpus(Path(db)); params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
print("读好", round(time.time() - t), "秒", params, flush=True); replay = Replay(corpus); sink = open(out, "w", encoding="utf-8")
for name in months.split(","):
    start = pd.Timestamp(name + "-01T00:00:00Z"); stop = min(start + pd.DateOffset(months=1), pd.Timestamp("2025-08-01T00:00:00Z")); t = time.time()
    games = [r for r in corpus.matches(start, stop) if r["kickoff_utc"] < stop]; data, targets, earned = replay.prepared(start, games)
    fits = {"现在": M.fit(data, start, params), "只看进球": M.fit(data, start, replace(params, mix=0.0)), "只看挣来": M.fit(data, start, replace(params, mix=1.0))}
    w = M._weights(*data.weight_inputs, params); have = (data.earned != data.actual).any(axis=1); by = {}
    index = {i: l for l, i in data.league_index.items()}; lg = np.asarray(data.leagues)[: len(w)]
    for i in np.unique(lg):
        k = lg == i; h = k & have
        by[index[i]] = [round(float((w[k][:, None] * data.actual[k]).sum() / w[k].sum()), 4), round(float((w[k][:, None] * data.earned[k]).sum() / w[k].sum()), 4), round(float(w[h].sum() / w[k].sum()), 3)]
    sink.write(json.dumps(dict(month=name, training=len(w), league=by), ensure_ascii=False) + "\n")
    for r, target in zip(games, targets, strict=True):
        row = dict(id=r["match_id"], league=r["league"], kind=competition_kind(r["league"]), at=r["kickoff_utc"].isoformat(), goals=[int(r["home_goals"]), int(r["away_goals"])], m={})
        for key, fit in fits.items():
            grid = np.asarray(fit.predict_score_matrix(target)); n = np.arange(grid.shape[0]); m = np.arange(grid.shape[1]); total = n[:, None] + m[None, :]
            row["m"][key] = [round(float(grid.sum(1) @ n), 4), round(float(grid.sum(0) @ m), 4), round(float(grid[total >= 3].sum()), 4), round(float(grid[0, 0]), 4)]
        sink.write(json.dumps(row, ensure_ascii=False) + "\n")
    sink.flush(); g = np.array([sum(r["goals"]) if "goals" in r else r["home_goals"] + r["away_goals"] for r in games], float)
    print(name, len(games), "场", round(time.time() - t), "秒 真", round(g.mean(), 3), flush=True)
print("用到截点以后的行", replay.used_after_cutoff)
