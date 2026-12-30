"""临场量数（草稿，不进仓库）：在「主干＋T268 参考改法＋T269 参考改法」上再加一个只在量数时用的口子：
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
with open(out, "a", encoding="utf-8") as sink:
    for week in weeks:
        cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
        batch = corpus.matches(cutoff, stop); result = [dict(p={}, s={}, t={}) for _ in batch]
        t = time.time(); context = replay._new_fold(cutoff, parameters); targets = context.targets(batch); took = time.time() - t
        made = {"底": [context.baseline.predict_score_matrix(x) for x in targets]}; spent = {}; coef = {}
        for key, trial in KINDS:
            t = time.time(); got = context.fold.predict(trial, targets); made[key] = [p["score_matrix"] for p in got]; spent[key] = round(time.time() - t, 1)
            if key == "d":
                if week == weeks[0]: say("键", sorted(got[0]), "人员", json.dumps(got[0].get("t164_inputs", {}).get("personnel", {}), ensure_ascii=False, default=str)[:900])
                for row, p in zip(result, got, strict=True):
                    slots = (p.get("t164_inputs") or {}).get("personnel") or {}
                    row["x"] = [[bool((slots.get(s) or {}).get("lineup_official")), (slots.get(s) or {}).get("lineup_attack_delta"), (slots.get(s) or {}).get("lineup_defense_delta"), ((slots.get(s) or {}).get("expected_lineup") or {}).get("source"), (slots.get(s) or {}).get("absence_players_n")] for s in ("home", "away")]
        for key, grids in made.items():
            for game, row, grid in zip(batch, result, grids, strict=True):
                grid = np.asarray(grid); hg, ag = game["home_goals"], game["away_goals"]
                h, d, a = float(np.tril(grid, -1).sum()), float(np.trace(grid)), float(np.triu(grid, 1).sum())
                row["p"][key] = [h, d, a]; row["s"][key] = -math.log(max(1e-15, crs(grid)[_score_label(hg, ag)])); row["t"][key] = -math.log(max(1e-15, ttg(grid)["7+" if hg + ag >= 7 else str(hg + ag)]))
        say(week, len(batch), "场 折", round(took), "秒 候选", spent, "拉开", round(context.baseline.dispersion, 3), rss(), "MB")
        for game, row in zip(batch, result, strict=True):
            hg, ag = game["home_goals"], game["away_goals"]
            row.update(id=game["match_id"], league=game["league"], at=game["kickoff_utc"].isoformat(), group=competition_kind(game["league"]), real="h" if hg > ag else "a" if hg < ag else "d")
            sink.write(json.dumps(row, ensure_ascii=False) + "\n")
        sink.flush(); del context, targets, made; gc.collect()
say("完", round(time.time() - t0), "秒", rss(), "MB")
