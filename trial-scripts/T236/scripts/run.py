"""用法：run.py <训练行 pkl> <参数 json> <起> <止> <步长> <结果 pkl> <做法,做法…>；做法 = now、g15、g30（只按国内联赛分组）、a15、a30（没有国内联赛的也分组）。断网跑，不带技术数据。"""
import json, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import level_strength as LS
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import _load_parameters

ROWS = pickle.load(open(sys.argv[1], "rb")); PARAMS, _ = _load_parameters(sys.argv[2])
def extra(p, r):
    h, a = int(r["home_goals"]), int(r["away_goals"]); q = p["probabilities"]
    named = q["crs"].get(f"{h}:{a}"); other = "胜其他" if h > a else "平其他" if h == a else "负其他"
    hafu = q["hafu"]; key = None
    if hafu and r.get("ht_home_goals") is not None and not pd.isna(r.get("ht_home_goals")):
        o = lambda x, y: "h" if x > y else "d" if x == y else "a"; key = o(r["ht_home_goals"], r["ht_away_goals"]) + o(h, a)
    return float(named if named is not None else q["crs"][other]), float(q["ttg"][str(h + a) if h + a < 7 else "7+"]), (float(hafu[key]) if key and key in hafu else None)
def job(arg):
    name, start, stop = arg; cut, end = pd.Timestamp(start, tz="UTC"), pd.Timestamp(stop, tz="UTC")
    train = [r for r in ROWS if r["kickoff_utc"] < cut]; todo = [r for r in ROWS if cut <= r["kickoff_utc"] < end]
    M._fit_strength = LS.level_fit(0 if name == "now" else int(name[1:]) / 100, others=name[0] == "a"); LS.LAST.clear()
    fitted = M.fit(train, cut, PARAMS, earned=M.fit_earned_goals(M._visible(train, cut), cutoff=cut))
    if name != "now": fitted = LS.with_unseen(fitted, todo, LS.LAST["levels"])
    out = []
    for r in todo:
        if r["league"] not in fitted.league_index: continue
        p = fitted.predict({k: v for k, v in r.items() if "goals" not in k}); q = p["probabilities"]["had"]
        out.append((r["match_id"], r["league"], r["kickoff_utc"], r["home_id"], r["away_id"], r["home_goals"], r["away_goals"], q["h"], q["d"], q["a"], p["expected_home_goals"], p["expected_away_goals"], *extra(p, r)))
    return name, start, out, dict(LS.LAST.get("levels", {})), fitted.dispersion
if __name__ == "__main__":
    cuts = [d.strftime("%Y-%m-%d") for d in pd.date_range(sys.argv[3], sys.argv[4], freq=sys.argv[5])]
    jobs = [(n, a, b) for a, b in zip(cuts, cuts[1:]) for n in sys.argv[7].split(",")]; t = time.time(); print("任务", len(jobs), flush=True)
    with ProcessPoolExecutor(3) as pool: done = list(pool.map(job, jobs, chunksize=1))
    pickle.dump(done, open(sys.argv[6], "wb")); print("用时", round(time.time() - t), "秒"); print({k: tuple(round(x, 2) for x in v) for k, v in done[-1][3].items()})
