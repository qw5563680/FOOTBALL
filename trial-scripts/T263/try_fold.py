"""参考程序在真库上走整周：带不带新加的几样各算一遍，量时间、内存、差多少。只读，断网。只拿 2025-08 以前的比赛看对错。
用法：try_fold.py <库> <参数文件> <输出.jsonl> <周一,周一,…> [样子,样子,…]
样子：none＝不带；all＝全带；-on_pitch＝全带但去掉这一样；+on_pitch＝只带这一样（+shape 这类同理）。"""
import gc, json, math, resource, sys, time
from dataclasses import replace
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
from zucai.predict.goal_pricing.league_standings import read_league_zones
try:
    from zucai.predict.goal_pricing.version_parameters import EXTRAS
except ImportError:
    EXTRAS = ()
db, params, out, weeks = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4].split(",")
shapes = (sys.argv[5] if len(sys.argv) > 5 else "none,all").split(",")
def extras(name):
    if name == "none": return ()
    if name == "all": return EXTRAS
    return tuple(e for e in EXTRAS if (e == name[1:]) == (name[0] == "+"))
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
t0 = time.time()
corpus = load_corpus(db, with_absences=True); say("corpus", round(time.time() - t0), "秒", rss(), "MB")
zones = read_league_zones(); engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose()
schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
replay = Replay(corpus, db, schedule, zones, None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters(json.loads(params.read_bytes())["model_version"], path=params)
base = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
t = time.time(); replay._player_history(); say("players", round(time.time() - t), "秒", rss(), "MB")
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); batch = corpus.matches(cutoff, cutoff + pd.Timedelta(days=7))
        t = time.time(); context = replay._new_fold(cutoff, config.parameters); targets = context.targets(batch); say(week, len(batch), "场 折", round(time.time() - t), "秒", rss(), "MB")
        for variant in ("t164-a", "t164-b"):
            for name in shapes:
                trial = replace(base, variant=variant, **({"extras": extras(name)} if EXTRAS else {}))
                t = time.time(); rows = context.fold.predict(trial, targets); spent = time.time() - t
                loss = {}
                if cutoff < utc("2025-07-25T00:00:00Z"):
                    crs = [-math.log(p["probabilities"]["crs"].get(f'{b["home_goals"]}:{b["away_goals"]}', 0) or 1e-9) for p, b in zip(rows, batch)]
                    had = [-math.log(p["probabilities"]["had"]["h" if b["home_goals"] > b["away_goals"] else "a" if b["home_goals"] < b["away_goals"] else "d"]) for p, b in zip(rows, batch)]
                    loss = dict(had=sum(had), goals=sum((p["expected_home_goals"] - b["home_goals"] * math.log(max(p["expected_home_goals"], 1e-9))) + (p["expected_away_goals"] - b["away_goals"] * math.log(max(p["expected_away_goals"], 1e-9))) for p, b in zip(rows, batch)))
                record = dict(week=week, variant=variant, shape=name, n=len(rows), seconds=round(spent, 1), **loss, rows=[[b["match_id"], round(p["expected_home_goals"], 6), round(p["expected_away_goals"], 6), *(round(p["probabilities"]["had"][x], 6) for x in "hda")] for p, b in zip(rows, batch)])
                sink.write(json.dumps(record, ensure_ascii=False) + "\n"); sink.flush()
                say(" ", variant, name, round(spent, 1), "秒", {k: round(v, 3) for k, v in loss.items()}, rss(), "MB")
        if week == weeks[0]:
            c = context.coefficients(replace(base, variant="t164-b", **({"extras": EXTRAS} if EXTRAS else {}))); say(json.dumps(c.get("personnel", c), ensure_ascii=False)[:3000])
        del context; gc.collect()
say("完", round(time.time() - t0), "秒", rss(), "MB")
