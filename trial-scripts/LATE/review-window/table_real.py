"""在「T263-1 附一＋附二＋附三」那棵树里跑：老截点（2025-07-28）的训练表，另外每队每场多记一格——猜的 11 人和真的 11 人，用同一把尺子各算一遍。不看任何预测成绩。用法（PYTHONPATH=src）：table_real.py <库> <截点> <输出>"""
import pickle, resource, sys, time
from pathlib import Path
import numpy as np
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits
from zucai.predict.goal_pricing import t164_replay as R, t164_model as T
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.predict.base import utc
db, cutoff, out = Path(sys.argv[1]), utc(sys.argv[2]), sys.argv[3]
mem = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
t = time.time(); corpus = R.load_corpus(db, with_absences=True); zones = R.read_league_zones(); engine = R._read_session(db)
with Session(engine) as session: rounds = R.read_schedule_rounds(session)
engine.dispose()
legacy = R.MotivationSchedule(corpus._fixtures, zones, rounds); schedule = R.MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
replay = R.Replay(corpus, db, schedule, zones, R.T157Trial("t157-b", 10, False, 0), metric_profile=R.FULL_METRIC_PROFILE, legacy_schedule=legacy)

# ---- 临场：同一场、同一刻，猜的 11 人和真的 11 人各算一遍（真的只为了量天花板，不进模型）----
from math import fsum
import zucai.predict.goal_pricing.t164_expected_lineup as X
REAL = {}; old = X.ExpectedLineups.evidence
def evidence(self, target, team, at, missing, lineup, squads, absence, *, details):
    slot = old(self, target, team, at, missing, lineup, squads, absence, details=details); key = (target["match_id"], team)
    if details or key in REAL: return slot
    side = "home" if target["home_id"] == team else "away"; P = self.players
    line = P._lineup(P._members(target, cutoff), side, cutoff, pregame=False)
    guess = tuple(slot["expected_lineup"].get("starters") or ()); cell = dict(side=side, guess_n=len(guess), listed=missing is not None, real_n=len(line.players) if line else 0)
    if line and len(line.players) == 11:
        recent = self.recent(team, min(at, target["kickoff_utc"])); rows = [g.minutes for g in recent if g.minutes]
        typical, _ = squads.recent_strength(team, reversed(recent)); scores, usual = self.scores_at(squads.cutoff), squads.teams.get(team, ())
        cell.update(games=len(recent), minutes_games=len(rows), same=len(set(guess) & set(line.players)) if len(guess) == 11 else None)
        for name, xi, places in (("real", line.players, line.positions), ("guess", guess, ())):
            if len(xi) != 11: continue
            now, _ = squads.lineup_strength(team, xi, positions=places); pitch = scores.evidence(team, xi, recent, usual)
            cell[name] = dict(players=None if now is None or typical is None else tuple(float(a - b) for a, b in zip(now, typical)), pitch=(pitch["today_attack"], pitch["today_defense"]),
                              minutes=fsum(min(r.get(p, 0), 90) for r in rows for p in xi) / (90 * len(rows)) if len(rows) >= 5 else None)
    REAL[key] = cell; return slot
X.ExpectedLineups.evidence = evidence
fields = dict({f: o[0] for f, o in R.AXES}, form_mode="both", opponent_adjusted=True, use_absence_counts=False)
trial = replay.trial_type(variant="t164-b", **fields, extras=EXTRAS); print("读", round(time.time() - t), mem(), trial, flush=True)
seen = []; real = T._fit_correction
def spy(features, truth, weights, offset, strength, shortage, **k):
    fit = real(features, truth, weights, offset, strength, shortage, **k)
    seen.append(dict(features=features.astype(np.float32), truth=truth, weights=weights, offset=offset, strength=strength, shortage=shortage, options=k)); return fit
T._fit_correction = spy
with threadpool_limits(limits=1):
    t = time.time(); fold = replay._new_fold(cutoff, R.Parameters()); print("准备", round(time.time() - t), mem(), flush=True)
    model = next(v for v in ([fold] + [getattr(fold, a) for a in dir(fold) if not a.startswith("__")]) if isinstance(v, T.CandidateFold))
    t = time.time(); model.fit(trial); print("拟合", round(time.time() - t), mem(), flush=True)
form, shortages, league, refs = model._training_form(trial); P = np.asarray(model._training_personnel(trial)); rows = model.rows
names = sum(T._full_personnel_fields(trial), ())
meta = [(r["match_id"], r["league"], r["kickoff_utc"], r["home_goals"], r["away_goals"], r["home_id"], r["away_id"]) for r in rows]
pickle.dump(dict(real=REAL, fits=seen, league=league, personnel=P.astype(np.float32), names=names, usual=model.usual_absent_minutes(trial), meta=meta, coef=model.coefficients(trial)), open(out, "wb"))
print("写好", len(rows), P.shape, "平常值", model.usual_absent_minutes(trial), mem())
for scope, c in model.coefficients(trial).items(): print(scope, {k: round(v, 4) for k, v in c["personnel"].items()})
