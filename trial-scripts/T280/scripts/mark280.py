"""真程序在真库上把哪些队认成国家队；认成国家队却踢过俱乐部赛事的、踢过国家队赛事却没认的，各是谁；各队长期强弱散开多少。用法：mark280.py <库> <截点日>。只用 2025-08 以前。"""
import sys, sqlite3, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, pandas as pd
from zucai.predict.goal_pricing import history, model as B
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.same_level_form import between_national_sides, competition_kind
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, day = sys.argv[1:3]; assert day <= "2025-08-01"; at = pd.Timestamp(day + "T00:00Z"); t0 = time.time(); base = read_version_parameters("t164-pre").parameters
rows = full_history(history.load_corpus(Path(db), date_late=True), at, neutral_venues=NeutralVenues.read(), captured_training_only=False); data = B.prepare(rows, at); mark = B._national_sides(data)
names = dict(sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True).execute("SELECT id,name FROM teams")); played = defaultdict(Counter)
for r in rows:
    for s in ("home", "away"): played[r[s + "_id"]][r["league"]] += 1
nat = {t for t, i in data.team_index.items() if mark[i]}; print("读", round(time.time() - t0), "秒；训练", len(rows), "场；队", len(mark), "；认成国家队", len(nat))
print("国家队赛事的场数", sum(between_national_sides(r["league"]) for r in rows), Counter(r["league"] for r in rows if between_national_sides(r["league"])).most_common(40))
some = lambda t: {k: v for k, v in played[t].items()}
print("认成国家队、也踢过别的赛事的：", [(names.get(t), some(t)) for t in nat if any(not between_national_sides(l) for l in played[t])][:30])
print("踢过国家队赛事、没认成国家队的：", [(names.get(t), some(t)) for t in played if t not in nat and any(between_national_sides(l) for l in played[t])][:40])
weights = np.bincount(data.attack, minlength=len(mark)); many = weights >= 10
for w in (0.0, 0.4, 0.6, 0.8):
    m = B.fit(data, at, B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, level_sd=0.5, home_sd=0.1, open_sd=0.1, national_sd=w)); s = (m.attack - m.defense) / 2; o = (m.attack + m.defense) / 2
    print("宽", w, "踢过十场以上的国家队", int((mark & many).sum()), "支，强弱散开（标准差）%.3f，进球多不多 %.3f；别的队 %d 支，%.3f，%.3f；国际友谊赛主场 %.3f，世预赛欧洲区 %.3f" % (s[mark & many].std(), o[mark & many].std(), int((~mark & many).sum()), s[~mark & many].std(), o[~mark & many].std(), np.exp(m.home_advantage[m.league_index["国际友谊赛"]]), np.exp(m.home_advantage[m.league_index["世预赛欧洲区"]])))
    if w in (0.0, 0.6):
        top = sorted((t for t in nat if weights[data.team_index[t]] >= 20), key=lambda t: -s[data.team_index[t]]); print("   最强", [(names[t], round(float(s[data.team_index[t]]), 2)) for t in top[:6]], "最弱", [(names[t], round(float(s[data.team_index[t]]), 2)) for t in top[-6:]])
print("完", round(time.time() - t0))
