"""复核 T269 用的数据：近况、休息、动力那些列，训练行按开球那一刻算（程序就是这样），要考的那几个月另外按「当周周一 08:00（北京）」和「当月 1 号」各算一份。只用 2025-07-28 以前的比赛。用法：asof.py <库> <输出>"""
import resource, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits
from zucai.predict.goal_pricing import t164_replay as R, t164_model as T
from zucai.predict.base import utc
db, out = Path(sys.argv[1]), sys.argv[2]; cutoff = utc("2025-07-28T00:00:00Z")
mem = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
t = time.time(); corpus = R.load_corpus(db, with_absences=True); zones = R.read_league_zones(); engine = R._read_session(db)
with Session(engine) as session: rounds = R.read_schedule_rounds(session)
engine.dispose()
legacy = R.MotivationSchedule(corpus._fixtures, zones, rounds); schedule = R.MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
replay = R.Replay(corpus, db, schedule, zones, R.T157Trial("t157-b", 10, False, 0), metric_profile=R.FULL_METRIC_PROFILE, legacy_schedule=legacy)
base = dict({f: o[0] for f, o in R.AXES}, form_mode="both", motivation=3, use_absence_counts=False)
print("读", round(time.time() - t), mem(), flush=True); saved = {}
with threadpool_limits(limits=1):
    t = time.time(); fold = replay._new_fold(cutoff, R.Parameters()).fold; rows = fold.rows; print("准备", round(time.time() - t), mem(), len(rows), flush=True)
    trials = {opp: replay.trial_type(variant="t164-b", **dict(base, opponent_adjusted=opp)) for opp in (False, True)}
    for opp, trial in trials.items():
        t = time.time(); form, shortage, league, refs = fold._training_form(trial); saved[f"form{int(opp)}"] = np.asarray(form, dtype=np.float32); print("近况", opp, form.shape, round(time.time() - t), mem(), flush=True)
    t = time.time(); saved["context"] = np.asarray(fold._training_context(3, refs), dtype=np.float32); saved["league"] = league; saved["shortage"] = shortage; print("动力", saved["context"].shape, round(time.time() - t), mem(), flush=True)
    test = [i for i, r in enumerate(rows) if r["kickoff_utc"] >= utc("2023-01-01T00:00:00Z")]; saved["test"] = np.array(test)
    for word in ("week", "month"):
        t = time.time(); forms = {0: [], 1: []}; contexts = []
        for i in test:
            row = rows[i]; ko = row["kickoff_utc"]; day = ko.normalize()
            at = day - pd.Timedelta(days=day.weekday()) if word == "week" else day.replace(day=1)
            for opp, trial in trials.items():
                f = fold._form_for(trial, row, at); values, _, domestic, reference = T._form_values(f, full=True); forms[int(opp)].append(T._form_columns(values, trial.families))
            contexts.append(fold._context_features(row, fold._motivation(row, at, 3, f), 3, reference)); assert bool(domestic) == bool(league[2 * i])
        for opp in (0, 1): saved[f"form{opp}_{word}"] = np.asarray(forms[opp], dtype=np.float32).reshape(2 * len(test), -1)
        saved[f"context_{word}"] = np.asarray(contexts, dtype=np.float32).reshape(2 * len(test), -1); print(word, len(test), round(time.time() - t), mem(), flush=True)
    # 对一遍：按开球那一刻算，和训练表里的一样
    worst = 0
    for i in test[::997]:
        row = rows[i]; f = fold._form_for(trials[True], row, row["kickoff_utc"]); values, *_ = T._form_values(f, full=True); worst = max(worst, np.abs(np.asarray(T._form_columns(values, trials[True].families), dtype=np.float32) - saved["form1"][2 * i:2 * i + 2]).max())
    print("开球那一刻重算，和训练表差", worst)
saved["meta"] = np.array([(r["match_id"], r["league"], str(r["kickoff_utc"]), r["home_goals"], r["away_goals"], r["home_id"], r["away_id"]) for r in rows], dtype=object); saved["ids"] = np.array([r["match_id"] for r in rows]); np.savez(out, **saved); print("写好", mem())
