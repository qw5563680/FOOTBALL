"""杯赛主场再量几种，全都在「联赛水平分层 0.5」（乙）上面加：按月截点往后猜当月（不带技术数据和伤停）。只读，不联网。
用法：home5.py <仓库> <数据提交> <出口.jsonl> <截点年-月>[,…]     （在带草稿改法的树里跑，PYTHONPATH=src）
乙＝只开分层；己＝同一个国内联赛的两队在国内杯赛碰上，进球多少和主场两项都当联赛的场（拟合和出预测）；
壬05、壬10、壬20＝每个赛事的主场往大家的平均收（高斯先验，松紧 0.05、0.10、0.20），别的不动；
癸＝己＋收 0.10；丑＝壬10＋每个赛事的进球多少也往平均收（0.20）；辛＝乙的拟合不动，只在出预测时换成联赛的主场、总进球不变。"""
import json, math, sys, time
from dataclasses import replace
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, "/".join(sys.argv[0].split("/")[:-2]) + "/dup")
from mini import build
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.replay import Replay, _score_label
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.derive import crs, had
repo, sha, out, months = sys.argv[1:5]
M.CUP_GROUNDS = True
t = time.time(); engine = build(repo, sha)
with Session(engine) as session: corpus = HistoryCorpus(session)
params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
print("读好", round(time.time() - t), "秒", params, flush=True)
replay = Replay(corpus); sink = open(out, "w", encoding="utf-8")
for name in months.split(","):
    start = pd.Timestamp(name + "-01T00:00:00Z"); stop = min(start + pd.DateOffset(months=1), pd.Timestamp("2025-08-01T00:00:00Z"))
    t = time.time(); games = [r for r in corpus.matches(start, stop) if r["kickoff_utc"] < stop]
    data, targets, _ = replay.prepared(start, games); plain = replace(data, grounds=None, last_leagues={}); whole = replace(data, leagues=data.grounds, whole=True)
    def fit(source, home=None, scoring=None):
        M.HOME_SD, M.SCORING_SD = home, scoring
        try: return M.fit(source, start, params, level_sd=0.5)
        finally: M.HOME_SD = M.SCORING_SD = None
    fits = {"乙": fit(plain), "己": fit(whole), "壬05": fit(plain, 0.05), "壬10": fit(plain, 0.10), "壬20": fit(plain, 0.20), "癸": fit(whole, 0.10), "丑": fit(plain, 0.10, 0.20)}
    fits["辛"] = replace(fits["乙"], last_leagues=data.last_leagues, keep_total=True)
    last = data.last_leagues; assert len(last) > 300 and data.whole is False and whole.whole is True
    for r, target in zip(games, targets, strict=True):
        assert r["match_id"] == target["match_id"]
        kind, k = competition_kind(r["league"]), r["kickoff_utc"]
        sides = [last.get(r[s + "_id"]) for s in ("home", "away")]
        sides = [e if e and k - e[1] <= pd.Timedelta(days=400) else None for e in sides]
        group = kind if kind != "cup" else "杯·同联赛" if all(sides) and sides[0][0] == sides[1][0] else "杯·不同联赛" if all(sides) else "杯·有一队没联赛"
        if kind == "cup" and not all(sides): group += "（主队没有）" if sides[1] else "（客队没有）" if sides[0] else "（都没有）"
        goals = r["home_goals"], r["away_goals"]; real = "h" if goals[0] > goals[1] else "a" if goals[0] < goals[1] else "d"
        row = dict(id=r["match_id"], league=r["league"], at=k.isoformat(), group=group, real=real, neutral=bool(r.get("neutral_venue")), p={}, s={})
        for key, fit in fits.items():
            grid = fit.predict_score_matrix(target); h = had(grid)
            row["p"][key] = [h["h"], h["d"], h["a"]]; row["s"][key] = -math.log(max(1e-15, crs(grid)[_score_label(*goals)]))
        sink.write(json.dumps(row, ensure_ascii=False) + "\n")
    weights = np.bincount(data.leagues, weights=np.tile(M._weights(*data.weight_inputs, params), 2), minlength=len(data.league_index)) / 2
    sink.write(json.dumps(dict(month=name, training=fits["乙"].training_rows, home={k: {l: round(float(math.exp(f.home_advantage[i])), 4) for l, i in f.league_index.items()} for k, f in fits.items()}, weight={l: round(float(weights[i]), 1) for l, i in data.league_index.items()}), ensure_ascii=False) + "\n"); sink.flush()
    print(name, "猜", len(games), "场", round(time.time() - t), "秒", flush=True)
print("用到截点以后的行", replay.used_after_cutoff)
