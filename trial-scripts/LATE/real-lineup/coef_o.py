"""临场量数的配套（草稿，不进仓库）：只打印外面那一层学出来的人员几格的权重，不出预测。
原说明：在「主干＋T268 参考改法＋T269 参考改法」上再加一个只在量数时用的口子：
环境变量 ZUCAI_ORACLE_LINEUP 没设＝现在的做法；=1＝把赛后才知道的真首发当成开球前就知道（学的时候、出预测的时候都这样）；
=2＝再加上「没有缺阵名单的场次也用真首发」。两个候选都用「不再多拉一遍」（T269 关掉）。
只读，断网，只用 2025-08 以前的比赛。用法：try_o.py <库> <输出.jsonl> <周一,周一,…>"""
import gc, json, math, os, resource, sys, time
from dataclasses import asdict, replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.derive import crs, ttg
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters
from zucai.predict.goal_pricing.replay import _read_session, _score_label
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters

db, out, weeks = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
t0 = time.time(); corpus = load_corpus(db, with_absences=True); say("读库", round(time.time() - t0), "秒", rss(), "MB")
engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose()
schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
replay = Replay(corpus, db, schedule, read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre"); parameters = LevelParameters(**asdict(config.parameters))
assert (parameters.level_sd, parameters.home_sd, parameters.open_sd) == (0.5, 0.1, 0.1)
simple = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
rich = replace(simple, motivation=3, form_mode="both", opponent_adjusted=True)
ARM = os.environ.get("ZUCAI_ORACLE_LINEUP", "0")
KINDS = [("d", replace(simple, variant="t164-b", widen=False)), ("d全", replace(rich, variant="t164-b", widen=False)), ("e", replace(simple, variant="t164-a", widen=False))]
say("口子", ARM, "参数", parameters, "候选", simple, "全", rich)
for week in weeks:
    cutoff = utc(week + "T00:00:00Z"); context = replay._new_fold(cutoff, parameters)
    for key, trial in KINDS:
        got = context.fold.coefficients(trial)
        for scope, part in got.items():
            say(week, "口子", ARM, key, scope, "人员几格的权重", json.dumps(part.get("personnel"), ensure_ascii=False))
    del context; gc.collect()
say("完", round(time.time() - t0), "秒", rss(), "MB")
