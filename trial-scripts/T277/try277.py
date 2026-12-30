"""T277 在整库、真程序里走几周：没改的底子和改了的各跑一遍（源码目录由 PYTHONPATH 给），记用时、内存、训练场数，把每场的比分表存下来。
只读、断网；准不准不在这里看，只看两边差多大。用法：try277.py <库> <出口.npz> <周一,周一,…> <轮次 match_rounds.jsonl>"""
import gc, inspect, json, resource, sys, time
from dataclasses import asdict, replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, fdorg_round, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, out, weeks = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
new = "date_late" in inspect.signature(load_corpus).parameters
t0 = time.time(); corpus = load_corpus(db, with_absences=True, **({"date_late": True} if new else {})); say("改了的" if new else "没改的", "读库", round(time.time() - t0), "秒", rss(), "MB")
engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose()
for key, provider, _, label, day, *_ in sorted((json.loads(line) for line in open(sys.argv[4], encoding="utf-8")), key=lambda r: (r[0], r[1])):
    if label: rounds.setdefault(key, fdorg_round(label, day) if provider == "fdorg" else label)
schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
replay = Replay(corpus, db, schedule, read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre"); parameters = LevelParameters(**asdict(config.parameters))
simple = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
KINDS = [("老参数", simple), ("全打开", replace(simple, motivation=3, form_mode="both", opponent_adjusted=True))]
save = {}
for week in weeks:
    cutoff = utc(week + "T00:00:00Z"); batch = corpus.matches(cutoff, cutoff + pd.Timedelta(days=7)); t = time.time()
    context = replay._new_fold(cutoff, parameters); targets = context.targets(batch)
    say(week, len(batch), "场要考；训练", len(context.fold.rows), "场；这一折", round(time.time() - t), "秒", rss(), "MB")
    inner = [context.fold.baseline.predict_score_matrix(row) for row in targets]; save[f"{week}|里面那一步"] = np.asarray(inner)
    for key, trial in KINDS:
        t = time.time(); save[f"{week}|{key}"] = np.asarray([p["score_matrix"] for p in context.fold.predict(trial, targets)]); say(" ", key, round(time.time() - t, 1), "秒", rss(), "MB")
    save[f"{week}|id"] = np.asarray([x["match_id"] for x in targets]); save[f"{week}|league"] = np.asarray([x["league"] for x in targets])
    del context, targets, inner; gc.collect()
np.savez_compressed(out, **save); say("完", round(time.time() - t0), "秒", rss(), "MB")
