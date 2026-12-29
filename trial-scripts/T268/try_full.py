"""T268 在真库上量新模型本身：长期实力分别用五个参数、只开联赛分层、两样都开，再叠上两个完整版候选。只读，断网，只用 2025-08 以前的比赛。
用法：try_full.py <库> <输出.jsonl> <周一,周一,…>
写法：现在＝五个参数；分层＝level_sd 0.5、home_sd 0；两样＝0.5 和 0.1。底＝长期实力那一层自己报；a、b＝两个候选，挑参数的起点；全＝近况、动力、对手修正都用上。"""
import gc, json, math, resource, sys, time
from dataclasses import asdict, replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.derive import crs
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
config = read_version_parameters("t164-pre"); now = config.parameters
simple = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
rich = replace(simple, motivation=3, form_mode="both", opponent_adjusted=True)
SETS = {"现在": now, "分层": LevelParameters(**asdict(now), level_sd=0.5, home_sd=0.0), "两样": LevelParameters(**asdict(now), level_sd=0.5, home_sd=0.1)}
say("参数", SETS["两样"], "候选", simple, "全", rich)
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
        batch = corpus.matches(cutoff, stop); result = [dict(p={}, s={}) for _ in batch]
        last = {}
        for row in corpus._known_results(cutoff):
            if competition_kind(row["league"]) == "league":
                for side in ("home_id", "away_id"):
                    if row[side] not in last or row["kickoff_utc"] > last[row[side]][1]: last[row[side]] = row["league"], row["kickoff_utc"]
        for name, parameters in SETS.items():
            t = time.time(); context = replay._new_fold(cutoff, parameters); targets = context.targets(batch); took = time.time() - t
            made = {"底": [context.baseline.predict_score_matrix(x) for x in targets]}; spent = {}
            for key, trial in (("a", replace(simple, variant="t164-a")), ("b", replace(simple, variant="t164-b")), ("a全", replace(rich, variant="t164-a")), ("b全", replace(rich, variant="t164-b"))):
                t = time.time(); made[key] = [p["score_matrix"] for p in context.fold.predict(trial, targets)]; spent[key] = round(time.time() - t, 1)
            for key, grids in made.items():
                for game, row, grid in zip(batch, result, grids, strict=True):
                    grid = np.asarray(grid); goals = game["home_goals"], game["away_goals"]
                    h, d, a = float(np.tril(grid, -1).sum()), float(np.trace(grid)), float(np.triu(grid, 1).sum())
                    row["p"][name + key] = [h, d, a]; row["s"][name + key] = -math.log(max(1e-15, crs(grid)[_score_label(*goals)]))
            say(week, name, len(batch), "场 折", round(took), "秒 候选", spent, rss(), "MB"); del context, targets, made; gc.collect()
        for game, row in zip(batch, result, strict=True):
            kind, k = competition_kind(game["league"]), game["kickoff_utc"]
            sides = [last.get(game[s + "_id"]) for s in ("home", "away")]
            sides = [e if e and k - e[1] <= pd.Timedelta(days=400) else None for e in sides]
            group = kind if kind != "cup" else "杯·同联赛" if all(sides) and sides[0][0] == sides[1][0] else "杯·不同联赛" if all(sides) else "杯·有一队或两队没联赛"
            hg, ag = game["home_goals"], game["away_goals"]
            row.update(id=game["match_id"], league=game["league"], at=k.isoformat(), group=group, real="h" if hg > ag else "a" if hg < ag else "d")
            sink.write(json.dumps(row, ensure_ascii=False) + "\n")
        sink.flush()
say("完", round(time.time() - t0), "秒", rss(), "MB")
