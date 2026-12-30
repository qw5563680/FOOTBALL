"""用法：worth_new.py <库> <出口.npz>：认得一支队、和把它当没有老比赛的新队，差多少。
2024-08 到 2025-07，每个月初拿正式模型的底（不带伤停）学一次，考那个月的比赛；每场的主队、客队各假装一次认不得。
只用 2025-08 以前的比赛。"""
import sys, time
from types import SimpleNamespace
import numpy as np
import pandas as pd
from zucai.predict.base import utc
from zucai.predict.goal_pricing import daily
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.same_level_form import competition_kind
db, out = sys.argv[1:3]
parameters, _ = daily._load_parameters(daily.DEFAULT_PARAMS)
t0 = time.time(); corpus = load_corpus(db); print("读", round(time.time() - t0), "秒", flush=True)
def had(m): return np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()])
rows = []
months = [pd.Timestamp(x, tz="UTC") for x in pd.date_range("2024-08-01", "2025-07-01", freq="MS")]
for at in months:
    history, counts, model, *_ = daily._cutoff_model(corpus, at, parameters, {}, SimpleNamespace(manifest_sha256="0" * 64), with_absences=False)
    end = at + pd.DateOffset(months=1); n = 0
    for m in corpus.matches(at, end):
        kind = competition_kind(m["league"])
        if kind == "league" or m["league"] not in model.league_index: continue
        c = [counts[m["home_id"]], counts[m["away_id"]]]
        if min(c) < 5: continue
        result = 0 if m["home_goals"] > m["away_goals"] else 1 if m["home_goals"] == m["away_goals"] else 2
        real = had(model.predict_score_matrix(m)); n += 1
        for side in (0, 1):
            blind = had(model.predict_score_matrix({**m, ("home_id", "away_id")[side]: -1}))
            rows.append((("uefa", "cup", "national", "other").index(kind) if kind in ("uefa", "cup", "national", "other") else 9, side, c[side], c[1 - side], result, *real, *blind))
    print(at.date(), n, "场", round(time.time() - t0), "秒", flush=True)
np.savez_compressed(out, rows=np.array(rows, dtype=float)); print("完")
