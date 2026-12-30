"""把装了 T263-1 五样的新模型在一个老截点（2025-07-28）的训练表拿出来：全部列、列名、底子、权重。不看任何预测成绩。用法：table.py <库> <截点> <输出>"""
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
pickle.dump(dict(fits=seen, league=league, personnel=P.astype(np.float32), names=names, usual=model.usual_absent_minutes(trial), meta=meta, coef=model.coefficients(trial)), open(out, "wb"))
print("写好", len(rows), P.shape, "平常值", model.usual_absent_minutes(trial), mem())
for scope, c in model.coefficients(trial).items(): print(scope, {k: round(v, 4) for k, v in c["personnel"].items()})
