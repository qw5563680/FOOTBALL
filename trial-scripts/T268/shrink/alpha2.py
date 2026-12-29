"""修正那一层（近况、动力、球员、缺阵）往 0 收得多紧：现在写死 1，换成别的数，老周次上准不准变多少。只读，断网，只用 2025-08 以前的周次，不拿来挑参数。
用法：alpha2.py <库> <输出.jsonl> <周一,周一,…> <松紧,松紧,…>    （在带 T268、T254、T259 参考改法的树里跑）
长期实力那一层照 T268（分层 0.5、收 0.10）；只换 _fit_correction 的力道，球员分那一层照旧；只看候选 b。
松紧写成一个数＝全都一样；写成「近况/别的/缺的人」三个数＝三组各用各的。解法换成带上下限的牛顿法（同一个目标，快）；头一周拿原来的解法对一遍。"""
import gc, json, math, resource, sys, time
from dataclasses import asdict, replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_model as M
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters
from zucai.predict.goal_pricing.replay import _read_session, _score_label
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, out, weeks, alphas = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(","), sys.argv[4].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
ALPHA = 1.0; real = M._fit_correction; FITS = []
from zucai.predict.goal_pricing.t157_model import _Fit
def newton(features, truth, weights, offset, strength, shortage, *, variant, league, ratio_columns, form_columns, positive_tail):
    assert variant == "t157-b"
    w = weights / weights.sum(); scales = np.sqrt(np.average(features**2, axis=0, weights=w)); scales[scales < 1e-6] = 1.0
    x = features / scales; n = x.shape[1]; other = n - form_columns - positive_tail
    a = np.repeat(ALPHA if isinstance(ALPHA, tuple) else (ALPHA,) * 3, (form_columns, other, positive_tail)).astype(float)
    lo = np.r_[np.zeros(form_columns), np.full(other, -6.0), np.zeros(positive_tail)]; hi = np.full(n, 6.0); s = np.zeros(n)
    value = lambda s: (lambda eta: float(w @ (np.exp(eta) - truth * eta) + 0.5 * a @ (s * s)))(offset + x @ s)
    f = value(s)
    for step in range(200):
        rate = np.exp(offset + x @ s); g = x.T @ (w * (rate - truth)) + a * s
        free = ~(((s <= lo) & (g > 0)) | ((s >= hi) & (g < 0)))
        if np.abs(np.where(free, g, 0)).max() < 1e-10: break
        part = x[:, free]; h = (part * (w * rate)[:, None]).T @ part + np.diag(a[free]); d = np.zeros(n); d[free] = -np.linalg.solve(h, g[free]); size = 1.0
        while True:
            new = np.clip(s + size * d, lo, hi); fresh = value(new)
            if fresh <= f + 1e-4 * (g @ (new - s)) or size < 1e-6: break
            size /= 2
        if f - fresh < 1e-15 and np.abs(new - s).max() < 1e-12: break
        s, f = new, fresh
    else: raise ValueError("没收住")
    STEPS.append(step); return _Fit(s / scales, 0.0, 0.0, 0.0)
CHECK, STEPS = [], []
def fit(*args, **kw):
    assert "regularization" not in kw
    t = time.time(); part = newton(*args, **kw); FITS.append(round(time.time() - t, 1))
    if CHECK and ALPHA == 1.0:
        t = time.time(); old = real(*args, regularization=1, **kw); say("和原来的解法比（力道 1）：每队预计进球最多差", float(np.abs(np.exp(old.changes(args[0], args[4], args[5])) / np.exp(part.changes(args[0], args[4], args[5])) - 1).max()), "用时", round(time.time() - t, 1), "对", FITS[-1], "秒")
    return part
M._fit_correction = fit
def level(x): return tuple(float(v) for v in x.split("/")) if "/" in x else float(x)
def label(a): return "/".join(f"{v:g}" for v in a) if isinstance(a, tuple) else f"{a:g}"
t0 = time.time(); corpus = load_corpus(db, with_absences=True); engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose(); say("读库", round(time.time() - t0), "秒", rss(), "MB")
replay = Replay(corpus, db, MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True), read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre"); parameters = LevelParameters(**asdict(config.parameters), level_sd=0.5, home_sd=0.1)
simple = replace(M.Trial(**config.trial), personnel_mode="expected", use_absence_counts=False, variant="t164-b")
rich = replace(simple, motivation=3, form_mode="both", opponent_adjusted=True)
TRIALS = {"b": simple, "b全": rich}; alphas = [level(x) for x in alphas]; CHECK.append(True)
say("参数", parameters, "候选", simple, "全", rich)
def losses(p, game):
    pick = "h" if game["home_goals"] > game["away_goals"] else "a" if game["home_goals"] < game["away_goals"] else "d"
    had = p["probabilities"]["had"]
    return [round(-math.log(had[pick]), 6), round(-math.log(p["probabilities"]["crs"][_score_label(game["home_goals"], game["away_goals"])]), 6), round(had["h"], 5), round(p["expected_home_goals"] + p["expected_away_goals"], 4)]
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
        t = time.time(); batch = corpus.matches(cutoff, stop); context = replay._new_fold(cutoff, parameters); targets = context.targets(batch)
        later = context.later_absences(targets); index = list(later); given = list(later.values()); took = time.time() - t
        rows = [dict(id=g["match_id"], week=week, league=g["league"], kind=competition_kind(g["league"]), s={}, l={}) for g in batch]; spent = {}; coef = {}
        for ALPHA in alphas:
            context.fold._fit.clear(); t = time.time(); FITS.clear(); STEPS.clear()
            for name, trial in TRIALS.items():
                key = f"{name}|{label(ALPHA)}"
                for row, game, p in zip(rows, batch, context.fold.predict(trial, targets), strict=True): row["s"][key] = losses(p, game)
                if given and name in ("b", "b全"):
                    for i, p in zip(index, context.fold.predict(trial, given), strict=True): rows[i]["l"][key] = losses(p, batch[i])
                coef[key] = {scope: {"people": part["personnel"], "ratio": [round(sum(v), 4) for v in part["form_ratios"].values()], "ref": part["reference_full_coefficient"]} for scope, part in context.fold.coefficients(trial).items() if "personnel" in part}
            spent[label(ALPHA)] = round(time.time() - t, 1), max(FITS), max(STEPS)
        ALPHA = 1.0; CHECK.clear(); sink.write(json.dumps(dict(week=week, matches=len(batch), changed=len(index), coef=coef), ensure_ascii=False) + "\n")
        for row in rows: sink.write(json.dumps(row, ensure_ascii=False) + "\n")
        sink.flush(); say(week, len(batch), "场，有名单", len(index), "折", round(took), "秒；各松紧用时、最慢一次拟合、最多几步", spent, rss(), "MB"); del context, targets, later, given, rows; gc.collect()
say("完", round(time.time() - t0), "秒", rss(), "MB")
