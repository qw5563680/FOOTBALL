"""T264 在真库上变多少：正式模型和新模型两个候选，同一周，分样开关。只数差多少，不看对错。只读，断网。
用法：try_t264.py <库> <match_rounds.jsonl> <新模型参数文件> <周一> <输出.jsonl> <样子,…>
样子：none、coach、playoffs、both；neutral、hosts（both 加上草稿中立场表，不带／带东道主，后面跟 =文件）"""
import gc, json, resource, sys, time
from dataclasses import replace
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, known_schedule, model, promotion_playoffs as pp
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, rounds_path, params, week, out, shapes = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
real = {}
def rounds(session):
    if not real:
        real.update(known_schedule._index_rounds(session))
        for line in open(rounds_path, encoding="utf-8"):
            r = json.loads(line); label = r[3]
            if label: real.setdefault(r[0], known_schedule.fdorg_round(label, r[4]) if r[1] == "fdorg" else label)
    return dict(real)
pp.read_schedule_rounds = rounds
cards, mark, read = history._coach_cards, pp.PromotionPlayoffs.mark, NeutralVenues.read
formal = json.loads((Path(model.__file__).resolve().parents[4] / "data/model/goal_pricing.json").read_bytes())
cutoff = utc(week + "T00:00:00Z"); t0 = time.time()
for shape in shapes:
    name, _, table = shape.partition("=")
    history._coach_cards = cards if name != "playoffs" and name != "none" else lambda session: frozenset()
    pp.PromotionPlayoffs.mark = mark if name not in ("none", "coach") else lambda self, rows: None
    NeutralVenues.read = classmethod(lambda cls, path=None, t=table: read(Path(t)) if t else read(path))
    t = time.time(); corpus = history.load_corpus(db, with_absences=True); say(name, "读库", round(time.time() - t), "秒", rss(), "MB")
    marked = sum(bool(r.get("promotion_playoff")) for r in corpus._published_results(cutoff)[0])
    batch = corpus.matches(cutoff, cutoff + pd.Timedelta(days=7)); result = dict(shape=name, week=week, n=len(batch), marked=marked, ids=[b["match_id"] for b in batch], names=[f'{b["league"]} {b["home"]}–{b["away"]}' for b in batch])
    zones = read_league_zones(); engine = _read_session(db)
    with Session(engine) as session: labels = rounds(session)
    engine.dispose()
    schedule = known_schedule.MotivationSchedule(corpus._fixtures, zones, labels, full_profile=True)
    replay = Replay(corpus, db, schedule, zones, None, metric_profile=model.FULL_METRIC_PROFILE)
    config = read_version_parameters(json.loads(params.read_bytes())["model_version"], path=params)
    base = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
    t = time.time(); context = replay._new_fold(cutoff, config.parameters); targets = context.targets(batch); say(" 折", round(time.time() - t), "秒", rss(), "MB")
    def keep(rows): return [[*(round(p["probabilities"]["had"][x], 7) for x in "hda"), round(p["expected_home_goals"], 6), round(p["expected_away_goals"], 6)] for p in rows]
    for variant in ("t164-a", "t164-b"):
        result[variant] = keep(context.fold.predict(replace(base, variant=variant), targets))
    result["flags"] = [[bool(r.get("neutral_venue")), bool(r.get("away_ground"))] for r in targets]
    result["base"] = keep([context.fold.baseline.predict(r) for r in targets])
    json.dump(result, open(out, "a", encoding="utf-8"), ensure_ascii=False); open(out, "a").write("\n")
    say(" 好", round(time.time() - t0), "秒", rss(), "MB", "附加赛", marked)
    del corpus, replay, context, targets, schedule; gc.collect()
