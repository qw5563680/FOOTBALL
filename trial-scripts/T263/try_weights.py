"""一个截点上，带和不带新加的几样，各项力度学出来多少（只看系数，不看成绩）。只读，断网。
用法：try_weights.py <库> <参数文件> <周一,周一,…> <输出.json>"""
import json, resource, sys, time
from dataclasses import replace
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import EXTRAS, read_version_parameters
db, params, weeks, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(","), Path(sys.argv[4])
def say(*a): print(*a, flush=True)
t0 = time.time()
corpus = load_corpus(db, with_absences=True); zones = read_league_zones(); engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose()
replay = Replay(corpus, db, MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True), zones, None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters(json.loads(params.read_bytes())["model_version"], path=params)
base = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
document = {}
for week in weeks:
    cutoff = utc(week + "T00:00:00Z"); context = replay._new_fold(cutoff, config.parameters)
    for variant in ("t164-a", "t164-b"):
        for name, extras in (("none", ()), ("all", EXTRAS), ("no_pitch", tuple(e for e in EXTRAS if e != "on_pitch"))):
            t = time.time(); found = context.coefficients(replace(base, variant=variant, extras=extras))["candidate"]
            document[f"{week} {variant} {name}"] = {group: values["personnel"] for group, values in found.items() if isinstance(values, dict) and "personnel" in values}
            say(week, variant, name, round(time.time() - t, 1), "秒", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024), "MB")
            for group, values in document[f"{week} {variant} {name}"].items(): say("  ", group, json.dumps({k: round(v, 4) for k, v in values.items() if isinstance(v, (int, float))}, ensure_ascii=False))
    out.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
say("完", round(time.time() - t0), "秒")
