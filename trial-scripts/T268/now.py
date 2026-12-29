"""现在这一刻的正式模型（不带技术数据和伤停）：每个赛事学出来的主场倍数、练了几场；接下来几周有哪些杯赛、超级杯，各报多少。只读，不联网。用法：now.py <仓库> <数据提交> <现在 ISO 带 Z> <往后几天>"""
import math, sys, time
import numpy as np, pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, "/".join(sys.argv[0].split("/")[:-2]) + "/dup")
from mini import build
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.replay import Replay
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.derive import had
from sqlalchemy import select
from zucai.models import Match, Team
repo, sha, at, days = sys.argv[1], sys.argv[2], pd.Timestamp(sys.argv[3]), int(sys.argv[4])
engine = build(repo, sha)
with Session(engine) as session:
    corpus = HistoryCorpus(session); names = {t.id: t.name for t in session.scalars(select(Team))}
    todo = [dict(match_id=m.match_id, source=m.source, league=m.league, home_id=m.home_team_id, away_id=m.away_team_id, kickoff_utc=pd.Timestamp(m.kickoff_utc)) for m in session.scalars(select(Match).where(Match.status == "scheduled"))]
todo = [r for r in todo if at < r["kickoff_utc"] <= at + pd.Timedelta(days=days) and competition_kind(r["league"]) == "cup"]
params = _load_parameters(DEFAULT_PARAMS); params = params[0] if isinstance(params, tuple) else params
replay = Replay(corpus); games = [dict(r) for r in todo]
data, targets, _ = replay.prepared(at, games)
fit = M.fit(data, at, params); n = np.bincount(data.leagues, minlength=len(data.league_index)) / 2
w = np.bincount(data.leagues, weights=np.tile(M._weights(*data.weight_inputs, params), 2), minlength=len(data.league_index)) / 2
rows = sorted((round(float(math.exp(fit.home_advantage[i])), 2), l, int(n[i]), round(float(w[i]), 1), round(float(math.exp(fit.log_league_rates[i])), 2), competition_kind(l)) for l, i in data.league_index.items())
print("练了", fit.training_rows, "场；赛事", len(rows), "个；默认主场", round(float(math.exp(fit.fallback_home_advantage)), 3))
for r in rows: print(r)
print("接下来", days, "天的国内杯赛和超级杯", len(todo), "场")
for r, t in sorted(zip(games, targets), key=lambda x: x[0]["kickoff_utc"]):
    h = had(fit.predict_score_matrix(t)); print(r["kickoff_utc"].strftime("%m-%d %H:%M"), r["league"], r["match_id"], names[r["home_id"]], "–", names[r["away_id"]], " ".join(f"{h[k]*100:.0f}" for k in "hda"), "中立" if t.get("neutral_venue") else "")
