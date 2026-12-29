"""总进球猜得太散，在新模型里改：一，长期实力那一层，每支队「攻＋防的平均」单独收窄（o10＝宽 0.10，现在等于 0.21）；二，近况那几列拆成「两队的差」「两队的和」，各学各的（拆）。
老周次上准不准变多少；只读，断网，只用 2025-08 以前的周次，不拿来挑参数。用法：new1.py <库> <输出.jsonl> <周一,…> <做法,…>    做法写成「宽/拆」：现/不、0.10/不、0.10/拆 …"""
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
ALPHA = 1.0; real = M._fit_correction; FITS = []; SPLIT = False
from zucai.predict.goal_pricing import model as B
STATE = {"sd": None}
raw_minimize = B.minimize
def squeeze(function, start, *, bounds, **options):
    """在原来的目标上加 ½·extra·Σ(攻＋防)²，让 (攻＋防)/2 的宽从 0.3/√2 变成 sd；系数是缩放过的，从界限反推。"""
    if STATE["sd"] is None: return raw_minimize(function, start, bounds=bounds, **options)
    n, w = STATE["n"], STATE["w"]; extra = (STATE["sd"] ** -2 - 2 * STATE["shrink"] ** -2) / 4; scales = 6.0 / np.asarray(bounds)[: 2 * n, 1]
    def penalised(x):
        loss, gradient = function(x); both = x[:n] * scales[:n] + x[n : 2 * n] * scales[n:]; gradient = gradient.copy()
        gradient[:n] += extra * both * scales[:n] / w; gradient[n : 2 * n] += extra * both * scales[n:] / w; return loss + 0.5 * extra * (both @ both) / w, gradient
    return raw_minimize(penalised, start, bounds=bounds, **options)
layer = B._fit_level_strength
def wide(data, parameters, weights, level_sd, home_sd=0.0, **kw):
    STATE.update(n=len(data.team_index), w=float(weights.sum()), shrink=parameters.shrink); return layer(data, parameters, weights, level_sd, home_sd, minimize=squeeze)
B._fit_level_strength = wide
from zucai.predict.goal_pricing.t157_model import _Fit
class Split:
    """近况的 R 列：自己这一边的分量 slopes，对面那一行同一列的分量 other。"""
    def __init__(self, slopes, other): self.slopes, self.other, self.intercept, self.reference, self.shortage_bonus = slopes, other, 0.0, 0.0, 0.0
    def changes(self, features, strength, shortage): return features @ self.slopes + features[np.arange(len(features)) ^ 1][:, : len(self.other)] @ self.other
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
def fit(features, *args, **kw):
    assert "regularization" not in kw
    t = time.time()
    if SPLIT:
        R = kw["ratio_columns"]; own, mate = features[:, :R], features[np.arange(len(features)) ^ 1][:, :R]
        part = newton(np.column_stack(((own - mate) / 2, (own + mate) / 2, features[:, R:])), *args, **{**kw, "form_columns": kw["form_columns"] + R})
        q, p = part.slopes[:R], part.slopes[R : 2 * R]; part = Split(np.r_[(q + p) / 2, part.slopes[2 * R :]], (p - q) / 2)
    else: part = newton(features, *args, **kw)
    FITS.append(round(time.time() - t, 1)); return part
def unused(*args, **kw):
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
TRIALS = {"b": simple, "b全": rich}; ways = [(None if w == "现" else float(w), c == "拆") for w, c in (x.split("/") for x in alphas)]
say("参数", parameters, "候选", simple, "全", rich)
def losses(p, game):
    pick = "h" if game["home_goals"] > game["away_goals"] else "a" if game["home_goals"] < game["away_goals"] else "d"
    had = p["probabilities"]["had"]
    total = min(game["home_goals"] + game["away_goals"], 7); ttg = list(p["probabilities"]["ttg"].values()); assert len(ttg) == 8
    return [round(-math.log(had[pick]), 6), round(-math.log(p["probabilities"]["crs"][_score_label(game["home_goals"], game["away_goals"])]), 6), round(-math.log(max(ttg[total], 1e-15)), 6), round(p["expected_home_goals"], 4), round(p["expected_away_goals"], 4)]
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
        t = time.time(); batch = corpus.matches(cutoff, stop); rows = [dict(id=g["match_id"], league=g["league"], kind=competition_kind(g["league"]), at=g["kickoff_utc"].isoformat(), goals=[int(g["home_goals"]), int(g["away_goals"])], m={}) for g in batch]; spent, coef = {}, {}
        for sd in dict.fromkeys(w for w, _ in ways):
            STATE["sd"] = sd; t = time.time(); context = replay._new_fold(cutoff, parameters); targets = context.targets(batch); fold = round(time.time() - t, 1)
            for SPLIT in (c for w, c in ways if w == sd):
                context.fold._fit.clear(); t = time.time(); FITS.clear(); STEPS.clear(); tag = f"{'现' if sd is None else sd:}/{'拆' if SPLIT else '不'}"
                for name, trial in TRIALS.items():
                    for row, game, p in zip(rows, batch, context.fold.predict(trial, targets), strict=True): row["m"][f"{name}|{tag}"] = losses(p, game)
                    coef[f"{name}|{tag}"] = {str(k): [np.round(v.slopes[: 2 * len(M.WINDOWS) * len(trial.families)], 4).tolist(), np.round(getattr(v, "other", np.zeros(0)), 4).tolist()] for k, v in context.fold.fit(trial).items()}
                spent[tag] = fold, round(time.time() - t, 1), max(FITS)
            del context, targets; gc.collect()
        sink.write(json.dumps(dict(week=week, matches=len(batch), coef=coef), ensure_ascii=False) + "\n")
        for row in rows: sink.write(json.dumps(row, ensure_ascii=False) + "\n")
        sink.flush(); say(week, len(batch), "场", spent, rss(), "MB")
say("完", round(time.time() - t0), "秒", rss(), "MB")
