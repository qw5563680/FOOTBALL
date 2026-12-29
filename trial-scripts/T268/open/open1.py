"""总进球猜得太散：把每支队「攻＋防」（开放不开放）那一半单独往平均收，两队强弱差那一半不动，看准不准。只看长期实力那一层。
每月 1 号截一次、猜当月；只读，断网，只看 2025-08 以前。
用法：open1.py <库文件> <出口.jsonl> <年-月>[,…]    （PYTHONPATH＝主干＋T268 参考改法的 src）
现在＝新模型的底子（联赛分层 0.5、主场收 0.1；攻、防各自宽 0.3）；o15＝「攻＋防的平均」宽 0.15（现在等于 0.21），o10、o07、o05、o03 类推；老＝正式模型那一层（不分层、不收主场）；老o10＝老的再收到 0.10。"""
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
raw_minimize, STATE = M.minimize, {"extra": 0.0, "n": 0}
def minimize(function, start, *, bounds, **options):
    """在原来的目标上加 ½·extra·Σ(攻＋防)²；系数是按 scales 缩放过的，从界限反推 scales。"""
    n, extra = STATE["n"], STATE["extra"]
    if not extra: return raw_minimize(function, start, bounds=bounds, **options)
    scales = 6.0 / np.asarray(bounds)[: 2 * n, 1]
    def penalised(x):
        loss, gradient = function(x); a, d = x[:n] * scales[:n], x[n : 2 * n] * scales[n:]
        both = a + d; loss = loss + 0.5 * extra * (both @ both) / STATE["w"]; gradient = gradient.copy()
        gradient[:n] += extra * both * scales[:n] / STATE["w"]; gradient[n : 2 * n] += extra * both * scales[n:] / STATE["w"]
        return loss, gradient
    return raw_minimize(penalised, start, bounds=bounds, **options)
for name in ("_fit_strength", "_fit_level_strength"): getattr(M, name).__kwdefaults__["minimize"] = minimize
t = time.time(); corpus = load_corpus(Path(db)); params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
values = {f: getattr(params, f) for f in ("half_life_days", "mix", "shrink", "season_discount", "coach_discount")}; new = M.LevelParameters(**values, level_sd=0.5, home_sd=0.1)
print("读好", round(time.time() - t), "秒", params, flush=True); replay = Replay(corpus); sink = open(out, "w", encoding="utf-8")
# 原来的罚＝½λ(a²＋d²)＝½·2λ·o²＋½·2λ·s²（o＝(a＋d)/2，s＝(a−d)/2）：o 的宽＝0.3/√2＝0.212。要它宽 sd：½·o²/sd²，差的那一份＝½(1/sd²−2λ)·(a＋d)²/4
extra = lambda sd: (sd**-2 - 2 * params.shrink**-2) / 4
VARIANTS = {"现在": (new, None), "o15": (new, 0.15), "o10": (new, 0.10), "o07": (new, 0.07), "o05": (new, 0.05), "o03": (new, 0.03), "老": (params, None), "老o10": (params, 0.10)}
for name in months.split(","):
    start = pd.Timestamp(name + "-01T00:00:00Z"); stop = min(start + pd.DateOffset(months=1), pd.Timestamp("2025-08-01T00:00:00Z")); t = time.time()
    games = [r for r in corpus.matches(start, stop) if r["kickoff_utc"] < stop]; data, targets, _ = replay.prepared(start, games); fits, info = {}, {}
    for key, (p, sd) in VARIANTS.items():
        STATE.update(n=len(data.team_index), extra=extra(sd) if sd else 0.0, w=2 * M._weights(*data.weight_inputs, p).sum())
        fits[key] = f = M.fit(data, start, p); a, d = np.asarray(f.attack), np.asarray(f.defense); info[key] = [round(float((a + d).std() / 2), 4), round(float((a - d).std() / 2), 4), round(float(f.dispersion), 4), round(float(f.rho), 4)]
    sink.write(json.dumps(dict(month=name, info=info), ensure_ascii=False) + "\n")
    for r, target in zip(games, targets, strict=True):
        goals = int(r["home_goals"]), int(r["away_goals"]); real = "h" if goals[0] > goals[1] else "a" if goals[0] < goals[1] else "d"
        row = dict(id=r["match_id"], league=r["league"], kind=competition_kind(r["league"]), at=r["kickoff_utc"].isoformat(), goals=goals, m={})
        for key, fit in fits.items():
            grid = np.asarray(fit.predict_score_matrix(target)); n = np.arange(grid.shape[0]); m = np.arange(grid.shape[1]); T = ttg(grid)
            row["m"][key] = [round(-math.log(max(1e-15, had(grid)[real])), 5), round(-math.log(max(1e-15, crs(grid)[_score_label(*goals)])), 5), round(-math.log(max(1e-15, list(T.values())[min(sum(goals), 7)])), 5), round(float(grid.sum(1) @ n), 4), round(float(grid.sum(0) @ m), 4)]
        sink.write(json.dumps(row, ensure_ascii=False) + "\n")
    sink.flush(); print(name, len(games), "场", round(time.time() - t), "秒", info, flush=True)
print("用到截点以后的行", replay.used_after_cutoff)
