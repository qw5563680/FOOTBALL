"""真程序（T280＋T279 两份，全库一起学，每月 1 号截一次、猜当月）：42 个国际赛事学不学，里外两层各准多少。只用 2025-08 以前。
补的比赛盖在只读库上面（临时表，库一个字不写），当成踢完三小时就知道，和回填进来的一样。外面那一层的列取自 table.npz（没补这些比赛时算的），整体拉开已经关掉（T269）。
用法：real279.py <库> <games.json> <table.npz> <groups/w2.py> <起月> <止月> <出口.pkl>"""
import json, pickle, sys, time
from dataclasses import replace
from pathlib import Path
import numpy as np, pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import overlay_clubs
from zucai.league_registry import load_registry
from zucai.predict.derive import crs, had
from zucai.predict.goal_pricing import history, model as B
from zucai.predict.goal_pricing.learned_competitions import extra_competitions, switched_off, without
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _score_label
from zucai.predict.goal_pricing.same_level_form import between_national_sides, competition_kind
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
db, games, table, helper, first, last, out = sys.argv[1:8]; assert last < "2025-08"; t0 = time.time(); say = lambda *a: print(*a, flush=True)
names = {int(k): v["config"]["league"] for k, v in load_registry()["providers"]["apif"].items() if v.get("history_only") and v["config"]["api_country"] == "World"}; ALL = frozenset().union(*extra_competitions().values()); assert len(names) == 42 and set(names.values()) == ALL
games = [g for g in json.loads(Path(games).read_text(encoding="utf-8")) if g[1] in names and g[2] >= 2023]
overlay_clubs.NAMES = names; more, results, teams, skipped, own = overlay_clubs.extras(db, games, set(names)); touched = {i for r in more for i in r[3:5]}
say("加", len(more), "场，库里本来有的", skipped, "，临时球队", len(teams))
overlay_clubs.HistoryCorpus = lambda session, **k: history.HistoryCorpus(session, date_late=True, **k)
c = overlay_clubs.corpus(db, more, results, teams); say("库读好", round(time.time() - t0), "秒")
src = Path(helper).read_text(encoding="utf-8"); a, b = src.index("def newton("), src.index("LF = {"); exec(src[a:b])
base = read_version_parameters("t164-pre").parameters; P = B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=base.shrink, season_discount=1.0, coach_discount=1.0)
ways = {"都学": P, "不学国家队": replace(P, extra_nations=False), "不学俱乐部": replace(P, extra_clubs=False), "都不学": replace(P, extra_nations=False, extra_clubs=False)}
end_all = pd.Timestamp("2025-08-01T00:00Z"); H = {}
for name, p in ways.items():
    t = time.time(); H[name] = full_history(c, end_all, neutral_venues=NeutralVenues.read(), left_out=switched_off(p)); say("读历史", name, len(H[name]), "场，", round(time.time() - t, 1), "秒")
T = np.load(table); n = len(T["match"]); at_id = {m: i for i, m in enumerate(T["match"].astype(str))}; day = T["day"].astype("datetime64[D]").astype(int); truth = T["truth"].astype(float); is_league = T["league"].astype(bool)[::2]
x = np.column_stack((T["form"].astype(float), np.where(T["reference"][:, None], 0.0, T["context"].astype(float)))); k = x.shape[1]
LF = {(h, a): _score_label(h, a) for h in range(25) for a in range(25)}
def price(rates, level, rho, dispersion, h, a):
    m = B.score_matrix(*np.exp(np.clip(rates, -40, 35)), league_mean=np.exp(level), dispersion=dispersion, rho=rho); w = had(m); y = "h" if h > a else "d" if h == a else "a"
    return -np.log(max(w[y], 1e-15)), -np.log(max(crs(m)[LF[h, a]], 1e-15)), max(w, key=w.get) == y, w["h"], w["d"], w["a"]
extra = ALL; info, res, outer_order, outer = [], {w: [] for w in ways}, [], {}; clock = {w: 0.0 for w in ways}
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); at0 = at.tz_localize(None).to_datetime64().astype("datetime64[D]").astype(int)
    todo = [r for r in H["都不学"] if at <= r["kickoff_utc"] < end]
    info += [(r["match_id"], r["league"], between_national_sides(r["league"]), competition_kind(r["league"]), sum(i in touched for i in (r["home_id"], r["away_id"])), pd.Timestamp(r["kickoff_utc"]).strftime("%G-%V")) for r in todo]
    test = [(r, at_id.get(r["match_id"], -1)) for r in todo]; test = [(r, i) for r, i in test if i >= 0]; outer_order += [i for _, i in test]
    for name, p in ways.items():
        t = time.time(); past = [r for r in H[name] if r["available_utc"] < at]; m = B.fit(B.prepare(past, at), at, p); clock[name] += time.time() - t
        for r in todo:
            level, _, _, l = _current_baseline(m, r); res[name].append((*price(l, level, m.rho, m.dispersion, int(r["home_goals"]), int(r["away_goals"])), *l))
        level, comp, strength, offset = (np.full(s, np.nan) for s in (n, 2 * n, 2 * n, 2 * n)); known = [(r, at_id.get(r["match_id"], -1)) for r in past]; known = [(r, i) for r, i in known if i >= 0]
        for r, i in known + test:
            l0, b0, s0, o0 = _current_baseline(m, r); level[i] = l0; comp[2 * i : 2 * i + 2] = b0; strength[2 * i : 2 * i + 2] = s0; offset[2 * i : 2 * i + 2] = o0
        both = {"乙": offset.copy(), "甲": offset.copy()}
        for half in (True, False):
            pi = np.array([i for _, i in known if is_league[i] == half]); te = np.array([i for _, i in test if is_league[i] == half], int)
            if not len(te): continue
            pr, tr = (np.stack((2 * v, 2 * v + 1), 1).ravel() for v in (pi, te)); weight = (2.0 ** (-(at0 - day[pi]) / 730.0)).repeat(2); lo, hi = np.r_[np.zeros(32), np.full(k - 32, -6.0)], np.full(k, 6.0)
            b = newton(x[pr], truth[pr], weight, offset[pr], lo, hi, np.ones(k)); both["乙"][tr] += x[tr] @ b
            if half: continue
            ones = np.ones((len(pr), 1)); xa = np.column_stack((x[pr], ones, strength[pr])); b = newton(xa, truth[pr], weight, comp[pr], np.r_[lo, -3, 0], np.r_[hi, 3, 60], np.r_[np.ones(k), 0, 0])
            both["甲"][tr] = comp[tr] + np.column_stack((x[tr], np.ones((len(tr), 1)), strength[tr])) @ b
        for which, rates in both.items():
            for _, i in test: outer.setdefault((which, name), []).append(price(rates[[2 * i, 2 * i + 1]], level[i], m.rho, 1.0, int(truth[2 * i]), int(truth[2 * i + 1])))
    say(f"{at:%Y-%m}", "考", len(todo), "表里有", len(test), {w: round(v, 1) for w, v in clock.items()}, round(time.time() - t0), "秒")
    pickle.dump(dict(info=info, inner={w: np.array(v, float) for w, v in res.items()}, order=outer_order, outer={q: np.array(v, float) for q, v in outer.items()}), open(out, "wb"))
say("完", round(time.time() - t0))
