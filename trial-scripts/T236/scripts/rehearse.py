"""照 T236 第二部分演一遍（少一样：我这份库没有接口的技术数据）。用法：rehearse.py <库> <结果 pkl> <第几份> <共几份> <正式参数 json>"""
import math, pickle, sys, time
from collections import defaultdict
from dataclasses import replace
import numpy as np, pandas as pd
import level236 as LV
from zucai.predict.base import utc
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.goal_pricing import model as M, replay as R
from zucai.predict.goal_pricing.daily import _load_parameters
from zucai.predict.goal_pricing.history import load_corpus

db, out, k, n, params = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), _load_parameters(sys.argv[5])[0]
REF, SEL, HOLD, END = map(utc, ("2022-08-01T00:00+08:00", R.SELECTION_START, R.HOLDOUT_START, "2026-12-25T00:00+00:00"))
t0 = time.time(); corpus = load_corpus(db); rp = R.Replay(corpus); print("读库", round(time.time() - t0), "秒", flush=True)
def folds(rows, kind):
    b = defaultdict(list)
    for r in rows: b[fold_cutoff(r["kickoff_utc"], kind)].append(r)
    return sorted(b.items())
jobs = [("选参", c, f) for c, f in folds(corpus.matches(SEL, HOLD), "weekly")] + [("留出", c, f) for c, f in folds(corpus.matches(HOLD, END), "weekly")] + [("参考", c, f) for c, f in folds(corpus.matches(REF, SEL), "monthly")]
if k == 0: print("折数", {b: sum(j[0] == b for j in jobs) for b in ("选参", "留出", "参考")}, "场数", {b: sum(len(j[2]) for j in jobs if j[0] == b) for b in ("选参", "留出", "参考")}, flush=True)
WIDTHS = (0.0, 0.15, 0.3, 0.5)
class Seen(M.GoalPricing):
    """没见过的队用这场所在赛事那一组的水平；team_index 不动。"""
res = []
import os
os.makedirs(out + ".d", exist_ok=True)
for number, (b, cutoff, batch) in list(enumerate(jobs))[k::n]:
    keep = f"{out}.d/{number:03}.pkl"
    if os.path.exists(keep): res.append(pickle.load(open(keep, "rb"))); continue
    t = time.time(); data, targets, _ = rp.prepared(cutoff, batch); prep = time.time() - t
    if len(targets) != len(batch): raise SystemExit("身份配不上")
    rows = {x["match_id"]: [x["league"], x["kickoff_utc"].value, x["home_id"], x["away_id"], x["home_goals"], x["away_goals"]] for x in batch}; info = []
    for w in WIDTHS:
        M._fit_strength = LV.level_fit(w) if w else LV.ORIGINAL; LV.LAST.clear(); t = time.time()
        model = M.fit(data, cutoff, params); used = time.time() - t; lv = dict(LV.LAST); unseen = helped = 0
        for x, target in zip(batch, targets, strict=True):
            m = model
            miss = [s for s in (target["home_id"], target["away_id"]) if s not in model.team_index]
            if miss:
                unseen += 1
                if w and target["league"] in lv["levels"]:
                    helped += 1; index, a, d = dict(model.team_index), list(model.attack), list(model.defense)
                    for s in miss: index[s] = len(a); a.append(lv["levels"][target["league"]][0]); d.append(lv["levels"][target["league"]][1])
                    m = replace(model, team_index=index, attack=np.array(a), defense=np.array(d))
            grid = m.predict_score_matrix(target); h, g = int(x["home_goals"]), int(x["away_goals"]); q = had(grid)
            share = m.half_share(target["league"]); hf = None
            if share is not None and x.get("ht_home_goals") is not None and not pd.isna(x.get("ht_home_goals")):
                o = lambda i, j: "h" if i > j else "d" if i == j else "a"; hf = hafu(grid, share["share"]).get(o(x["ht_home_goals"], x["ht_away_goals"]) + o(h, g))
            tt = ttg(grid); rows[x["match_id"]].append((q["h"], q["d"], q["a"], crs(grid)[R._score_label(h, g)], tt.get(str(h + g), tt.get("7+")), hf))
        info.append((w, used, lv.get("nit"), lv.get("nfev"), lv.get("ties"), lv.get("how"), lv.get("size"), unseen, helped, lv.get("levels")))
    res.append((b, cutoff.isoformat(), prep, info, rows)); pickle.dump(res[-1], open(keep + ".tmp", "wb")); os.replace(keep + ".tmp", keep); print(b, cutoff.date(), len(batch), "场 准备", round(prep, 1), "拟合", [round(i[1], 1) for i in info], "迭代", [i[2] for i in info], flush=True)
pickle.dump((res, rp.used_after_cutoff), open(out, "wb")); print("完", round(time.time() - t0), "秒，截点之后", rp.used_after_cutoff)
