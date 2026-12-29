"""T259：参考改法放到真库上走几个老周次：换了名单的有几场、多用几秒、内存；老周次本来一份赛前名单都没有，粗看差多少（只收 2025-08 以前的周，不作数）。
用法：try_later.py <库> <周一,周一…>     （在带参考改法的树里跑，PYTHONPATH=src，断网）"""
import math, resource, sys, time
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.replay import _json, _read_session, _score_label
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, weeks = Path(sys.argv[1]), sys.argv[2].split(","); rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
corpus = load_corpus(db, with_absences=True); engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose()
replay = Replay(corpus, db, MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True), read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre"); trial = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False, variant="t164-b", motivation=3, form_mode="both", opponent_adjusted=True)
box = []
for week in weeks:
    cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
    batch = corpus.matches(cutoff, stop); context = replay._new_fold(cutoff, config.parameters); targets = context.targets(batch)
    t = time.time(); official = context.fold.predict(trial, targets); first = time.time() - t; memory = rss()
    t = time.time(); later = context.later_absences(targets); changed = context.fold.predict(trial, list(later.values())); extra = time.time() - t
    same = _json(context.fold.predict(trial, targets)) == _json(official); moved = []
    for i, new in zip(later, changed, strict=True):
        old, game = official[i], batch[i]; pick = "h" if game["home_goals"] > game["away_goals"] else "a" if game["home_goals"] < game["away_goals"] else "d"; label = _score_label(game["home_goals"], game["away_goals"])
        moved.append(max(abs(new["probabilities"]["had"][k] - old["probabilities"]["had"][k]) for k in "hda") * 100)
        box.append([math.log(old["probabilities"]["had"][pick] / new["probabilities"]["had"][pick]), math.log(old["probabilities"]["crs"][label] / new["probabilities"]["crs"][label])])
    say(week, len(batch), "场，换了名单", len(later), "场；主候选", round(first, 1), "秒，多算这一行", round(extra, 1), "秒；内存", memory, "→", rss(), "MB；正式那份再算一遍一样", same, "；最多动几个点", round(max(moved, default=0), 2), "平均", round(float(np.mean(moved)) if moved else 0, 2))
    del context, targets
a = np.array(box); say("粗看（老周次，不作数）", len(a), "场，胜平负、比分的差", np.round(a.mean(0), 4), "标准误", np.round(a.std(0, ddof=1) / math.sqrt(len(a)), 4))
