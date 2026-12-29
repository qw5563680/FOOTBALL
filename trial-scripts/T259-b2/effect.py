"""缺阵名单给新模型带来的到底是什么：同一折、同一套系数，把「后来才有的名单」拆成三种喂法。只读，断网，只用 2025-08 以前的周次，不拿来挑参数。
全＝照 T259（记号＋强弱差都用）；只记号＝只告诉它「有名单」，强弱差当 0；只强弱＝强弱差照用，「有名单」那个记号不给。
用法：effect.py <库> <输出.jsonl> <周一,周一,…>   （在带 T259 参考改法的树里跑）"""
import gc, json, math, resource, sys, time
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_model as M
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.replay import _read_session, _score_label
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, out, weeks = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
MODE = None; real = M._full_personnel_columns; TRAIN = []
def columns(trial, counts, evidence, *, use_absences, disabled):
    rows = real(trial, counts, evidence, use_absences=use_absences, disabled=disabled)
    if MODE == "只记号": rows = [[*r[:-2], 0.0, 0.0] for r in rows]
    if MODE == "只强弱": rows = [[0.0] * (len(r) - 2) + list(r[-2:]) for r in rows]
    return rows
M._full_personnel_columns = columns
t0 = time.time(); corpus = load_corpus(db, with_absences=True); engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose(); say("读库", round(time.time() - t0), "秒", rss(), "MB")
replay = Replay(corpus, db, MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True), read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre")
simple = replace(M.Trial(**config.trial), personnel_mode="expected", use_absence_counts=False, variant="t164-b")
say("候选", simple)
def losses(p, game):
    pick = "h" if game["home_goals"] > game["away_goals"] else "a" if game["home_goals"] < game["away_goals"] else "d"
    return [-math.log(p["probabilities"]["had"][pick]), -math.log(p["probabilities"]["crs"][_score_label(game["home_goals"], game["away_goals"])]), p["expected_home_goals"], p["expected_away_goals"], p["probabilities"]["had"]["h"]]
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
        t = time.time(); batch = corpus.matches(cutoff, stop); context = replay._new_fold(cutoff, config.parameters); targets = context.targets(batch); MODE = None
        official = context.fold.predict(simple, targets); later = context.later_absences(targets); index = list(later); given = list(later.values()); made = {}
        for MODE in ("全", "只记号", "只强弱"): made[MODE] = context.fold.predict(simple, given)
        MODE = None; people = {scope: part["personnel"] for scope, part in context.fold.coefficients(simple).items() if "personnel" in part}
        # 训练里带得上名单的行占多少
        cols = context.fold._training_personnel(simple); known = np.asarray(cols)[:, 0]
        sink.write(json.dumps(dict(week=week, matches=len(batch), changed=len(index), personnel=people, trained=len(known), with_roster=int(known.sum()), spread=float(np.abs(np.asarray(cols)[:, -2:][known > 0]).mean()))) + "\n")
        for at, i in enumerate(index):
            game = batch[i]; entry = made["全"][at]["t164_inputs"]
            sink.write(json.dumps(dict(id=game["match_id"], week=week, league=game["league"], at=str(game["kickoff_utc"]), goals=[int(game["home_goals"]), int(game["away_goals"])], official=losses(official[i], game), **{k: losses(v[at], game) for k, v in made.items()},
                missing={s: (entry.get("absence") or {}).get(s) for s in ("home", "away")}, delta={s: [entry["personnel"].get(s, {}).get("lineup_attack_delta"), entry["personnel"].get(s, {}).get("lineup_defense_delta")] for s in ("home", "away")}), ensure_ascii=False) + "\n")
        sink.flush(); say(week, len(batch), "场，换了", len(index), "场", round(time.time() - t), "秒", rss(), "MB", {k: {a: round(b, 3) for a, b in v.items()} for k, v in people.items()}, "训练带名单", int(known.sum()), "/", len(known))
        del context, targets, official, later, given, made; gc.collect()
say("完", round(time.time() - t0), "秒", rss(), "MB")
