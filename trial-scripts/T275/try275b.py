"""T275 在整库、真程序里走一周：平局开关开、关各出一份，记用时、内存、学出来的几个数、认出几场「两回合第二场」，并拿 score_matrix 逐场对 draw_shares 和 score_tables。
只读、断网，只用 2025-08 以前的比赛；准不准不在这里看。同一份脚本也能在没有这个开关的底子上跑（只出「关」的）。
用法：try275b.py <库> <出口.npz> <周一,周一,…> <轮次 match_rounds.jsonl>（老库没有 match_rounds 那张表，照程序同一套先后补进来：索引 → 接口 → football-data.org）"""
import gc, json, resource, sys, time
from dataclasses import asdict, fields, replace
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, fdorg_round, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, score_matrix
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, out, weeks = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
t0 = time.time(); corpus = load_corpus(db, with_absences=True); say("读库", round(time.time() - t0), "秒", rss(), "MB")
engine = _read_session(db)
with Session(engine) as session: rounds = read_schedule_rounds(session)
engine.dispose(); had = len(rounds); differ = 0
for key, provider, _, label, day, *_ in sorted((json.loads(line) for line in open(sys.argv[4], encoding="utf-8")), key=lambda r: (r[0], r[1])):
    if label:
        label = fdorg_round(label, day) if provider == "fdorg" else label
        differ += rounds.setdefault(key, label) != label
say("轮次：库里的索引", had, "补上以后", len(rounds), "不一致", differ)
schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
replay = Replay(corpus, db, schedule, read_league_zones(), None, metric_profile=FULL_METRIC_PROFILE)
config = read_version_parameters("t164-pre"); parameters = LevelParameters(**asdict(config.parameters))
simple = replace(Trial(**config.trial), personnel_mode="expected", use_absence_counts=False)
rich = replace(simple, motivation=3, form_mode="both", opponent_adjusted=True)
new = "draws" in {f.name for f in fields(Trial)}; say("有平局开关", new, "参数", parameters)
KINDS = [(name + tag, replace(trial, **change)) for tag, trial in (("", simple), ("全", rich)) for name, change in (("开着拉开", {}), ("不拉开", {"widen": False}))]
if new: KINDS += [(k + "＋平局", replace(t, draws=True)) for k, t in KINDS]
save = {}
for week in weeks:
    cutoff = utc(week + "T00:00:00Z"); stop = cutoff + pd.Timedelta(days=7); assert stop <= utc("2025-08-01T00:00:00Z")
    batch = corpus.matches(cutoff, stop); t = time.time(); context = replay._new_fold(cutoff, parameters); targets = context.targets(batch); say(week, len(batch), "场 折", round(time.time() - t), "秒", rss(), "MB")
    for key, trial in KINDS:
        t = time.time(); made = context.fold.predict(trial, targets); save[f"{week}|{key}"] = np.asarray([p["score_matrix"] for p in made]); say(" ", key, round(time.time() - t, 1), "秒", rss(), "MB")
        if new and trial.draws:
            say("   学出来", asdict(context.fold.draw_factors(trial)), "要考的里头两回合第二场", [(p["t164_inputs"]["decided_first_leg"]["match_id"], x["league"], x["match_id"]) for p, x in zip(made, targets) if "decided_first_leg" in p["t164_inputs"]][:12])
    save[f"{week}|id"] = np.asarray([x["match_id"] for x in targets]); np.savez_compressed(out, **save)
    if new:
        from zucai.predict.goal_pricing.t275_draws import draw_shares, score_tables
        fold = context.fold; trial = replace(rich, widen=False, draws=True); fold.fit(trial); rates = fold._training_rates[replace(trial, widen=True, draws=False)]
        kinds = fold._draw_history._kinds; league = kinds == "league"; say("  训练里各类多少场", {str(k): int((kinds == k).sum()) for k in np.unique(kinds)})
        pick = np.linspace(0, len(fold.rows) - 1, 3000).astype(int); levels = np.asarray([_current_baseline(fold.baseline, fold.rows[i])[0] for i in pick])
        for widen in (True, False):
            wide = fold.baseline.dispersion if widen else 1.0; shares = draw_shares(rates[pick], levels, dispersion=wide, rho=fold.baseline.rho); tables = score_tables(rates[pick], levels, dispersion=wide, rho=fold.baseline.rho); worst = apart = 0
            for i, level, share, table in zip(pick, levels, shares, tables):
                m = score_matrix(*np.exp(rates[i]), league_mean=np.exp(level), dispersion=wide, rho=fold.baseline.rho); d = np.diag(m); worst = max(worst, abs(d[:2].sum() - share[0]), abs(d[2:].sum() - share[1])); apart = max(apart, np.abs(m - table).max())
            say("  draw_shares 和 score_matrix 差最多", worst, "score_tables 差最多", apart)
        t = time.time(); find = fold._draw_history.decided_first_leg; found = [find(row, row["kickoff_utc"]) for row, dom in zip(fold.rows, league) if not dom]; say("  训练里不是联赛的", len(found), "其中头一场分出胜负的第二场", sum(f is not None for f in found), round(time.time() - t, 1), "秒")
        save[f"{week}|second"] = np.asarray([row["match_id"] for row, dom in zip(fold.rows, league) if not dom and find(row, row["kickoff_utc"]) is not None])
    del context, targets, made; gc.collect()
np.savez_compressed(out, **save); say("完", round(time.time() - t0), "秒", rss(), "MB")
