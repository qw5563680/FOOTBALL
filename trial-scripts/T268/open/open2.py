"""接着 open1.py：在「开放那一半单独往平均收」（T268 参考改法的 open_sd，用单子附二的程序）上再试两样，只看长期实力那一层，只看 2025-08 以前。
组1／组2＝「联赛高低」那一层的攻＋防也单独收，宽 0.10／0.20（现在 0.5/√2＝0.35）；半＝「拉开程度」只拉两队的差，不拉两队一共进几个
用法：open2.py <库文件> <出口.jsonl> <年-月>[,…]"""
import json, math, sys, time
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
raw_minimize, raw_shape, raw_matrix, STATE = M.minimize, M._fit_score_shape, M.score_matrix, {"extra": 0.0, "half": False}
def minimize(function, start, *, bounds, **options):
    """联赛那一层（第 2n…2n+2g 个数）的攻＋防另加 ½·extra·Σ(攻＋防)²。"""
    extra = STATE["extra"]
    if not extra: return raw_minimize(function, start, bounds=bounds, **options)
    n, g, s = STATE["n"], STATE["g"], 6.0 / np.asarray(bounds)[: 2 * (STATE["n"] + STATE["g"]), 1]
    A, D = slice(2 * n, 2 * n + g), slice(2 * n + g, 2 * n + 2 * g)
    def penalised(x):
        loss, gradient = function(x); both = x[A] * s[A] + x[D] * s[D]; gradient = gradient.copy()
        gradient[A] += extra * both * s[A] / STATE["w"]; gradient[D] += extra * both * s[D] / STATE["w"]
        return loss + 0.5 * extra * (both @ both) / STATE["w"], gradient
    return raw_minimize(penalised, start, bounds=bounds, **options)
M._fit_level_strength.__kwdefaults__["minimize"] = minimize
def shape(logs, strength, goals, weights): return raw_shape(logs, logs.reshape(2, -1).mean(axis=0) if STATE["half"] else strength, goals, weights)
def matrix(home, away, *, league_mean, dispersion, rho): return raw_matrix(home, away, league_mean=math.sqrt(home * away) if STATE["half"] else league_mean, dispersion=dispersion, rho=rho)
M._fit_score_shape, M.score_matrix = shape, matrix
t = time.time(); corpus = load_corpus(Path(db)); params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
values = {f: getattr(params, f) for f in ("half_life_days", "mix", "shrink", "season_discount", "coach_discount")}
new = lambda o: M.LevelParameters(**values, level_sd=0.5, home_sd=0.1, open_sd=o)
print("读好", round(time.time() - t), "秒", params, flush=True); replay = Replay(corpus); sink = open(out, "w", encoding="utf-8")
extra = lambda sd: (sd**-2 - 2 * 0.5**-2) / 4
VARIANTS = {"o10": (.10, None, 0), "现在": (.0, None, 0), "o10组1": (.10, .10, 0), "o10组2": (.10, .20, 0), "o07组1": (.07, .10, 0), "现在半": (.0, None, 1), "o15半": (.15, None, 1), "o10半": (.10, None, 1), "o07半": (.07, None, 1)}
for name in months.split(","):
    start = pd.Timestamp(name + "-01T00:00:00Z"); stop = min(start + pd.DateOffset(months=1), pd.Timestamp("2025-08-01T00:00:00Z")); t = time.time()
    games = [r for r in corpus.matches(start, stop) if r["kickoff_utc"] < stop]; data, targets, _ = replay.prepared(start, games); fits, info = {}, {}
    groups = len(set(M._level_groups(data).values()))
    for key, (o, sd, half) in VARIANTS.items():
        p = new(o); STATE.update(n=len(data.team_index), g=groups, extra=extra(sd) if sd else 0.0, half=bool(half), w=2 * M._weights(*data.weight_inputs, p).sum())
        fits[key] = f = M.fit(data, start, p); L = np.array(list(f.group_strengths.values())); info[key] = [round(float(L.sum(1).std() / 2), 3), round(float((L[:, 0] - L[:, 1]).std() / 2), 3), round(float(f.dispersion), 3)]
    sink.write(json.dumps(dict(month=name, info=info), ensure_ascii=False) + "\n")
    for r, target in zip(games, targets, strict=True):
        goals = int(r["home_goals"]), int(r["away_goals"]); real = "h" if goals[0] > goals[1] else "a" if goals[0] < goals[1] else "d"
        row = dict(id=r["match_id"], league=r["league"], kind=competition_kind(r["league"]), at=r["kickoff_utc"].isoformat(), goals=goals, m={})
        for key, fit in fits.items():
            STATE["half"] = bool(VARIANTS[key][2]); grid = np.asarray(fit.predict_score_matrix(target)); n = np.arange(grid.shape[0]); m = np.arange(grid.shape[1]); T = ttg(grid)
            row["m"][key] = [round(-math.log(max(1e-15, had(grid)[real])), 5), round(-math.log(max(1e-15, crs(grid)[_score_label(*goals)])), 5), round(-math.log(max(1e-15, list(T.values())[min(sum(goals), 7)])), 5), round(float(grid.sum(1) @ n), 4), round(float(grid.sum(0) @ m), 4)]
        sink.write(json.dumps(row, ensure_ascii=False) + "\n")
    sink.flush(); print(name, len(games), "场", round(time.time() - t), "秒", info, flush=True)
print("用到截点以后的行", replay.used_after_cutoff)
