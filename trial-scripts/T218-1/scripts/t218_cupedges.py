# 新模型「杯赛进程」：赛季靠日期猜 → 按原件页上写的分届，训练里有几个边（一场比赛的一边）读到的值会变
# t218_cupedges.py <root> <db> <seasons.json> <参数文件> <截点>
import json, sqlite3, sys, time
from collections import Counter, defaultdict
root, db, sj, cut = sys.argv[1:5]
sys.path.insert(0, root + "/src")
t = time.time()
import pandas as pd
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import history, t164_context, known_schedule as ks, health_check as hc
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, CupResultHistory, read_schedule_rounds
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
page = json.load(open(sj)); year = {k: v[1] for k, v in page.items()}
for m, p in con.execute("select match_id,provider_match_id from match_rounds where provider='apif'"):
    if p in page: year.setdefault(m, page[p][1])
cutoff = pd.Timestamp(cut)
corpus = history.load_corpus(Path(db), with_absences=True)
venues = hc.NeutralVenues.read(); zones = hc.read_league_zones()
engine = hc._read_session(Path(db))
with Session(engine) as s: rounds = read_schedule_rounds(s)
engine.dispose()
rows = t164_context.full_history(corpus, cutoff, neutral_venues=venues)
sched = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
print("读好", len(rows), round(time.time() - t, 1), "秒", flush=True)
use = [r for r in rows if pd.Timestamp(r["kickoff_utc"]) >= pd.Timestamp("2023-01-01", tz="UTC")]
old = CupResultHistory(rows, sched)
a = [(old.context(r, "home", pd.Timestamp(r["kickoff_utc"])), old.context(r, "away", pd.Timestamp(r["kickoff_utc"]))) for r in use]
print("旧的算完", round(time.time() - t, 1), flush=True)
# 哪些杯赛按页上写的分届和按日期猜对不上（2022 年以后）
span = defaultdict(lambda: defaultdict(list))
fix = {f.match_id: f for f in sched._fixtures}
for f in sched._fixtures:
    y = year.get(f.match_id)
    if y and sched.kind(f.league) in ("cup", "uefa"): span[f.league][y].append((f.kickoff, sched.cup_season(f.kickoff, f.league)))
out = Counter()
class New(CupResultHistory):
    pass
import types
def label(self, kickoff, league, match_id=None):
    y = year.get(match_id)
    return ("页", y) if y and league in REDO else MotivationSchedule.cup_season(self, kickoff, league)
REDO = set(sys.argv[5].split(","))
class Sched(MotivationSchedule): pass
def ctx(hist, row, side):
    s = hist.schedule; k = pd.Timestamp(row["kickoff_utc"]); team = row[side + "_id"]
    st = defaultdict(list)
    for league in set(hist._leagues.get(team, ())) | set(s._cup_leagues.get(team, ())):
        kind = s.kind(league)
        if kind not in ("uefa", "cup"): continue
        if league in REDO:
            names = [("页", y) for y, v in span[league].items() if min(v)[0] - pd.Timedelta(days=30) <= k <= max(v)[0]]
        else: names = [s.cup_season(k, league)]
        for season in names:
            fut = future(s, team, league, season, k)
            if hist._known((team, league, season), k) or fut is not None:
                st[kind].append(status(hist, team, league, season, k, fut))
    def comb(x): return 1 if 1 in x else 0 if x and all(v == 0 for v in x) else None
    return {"europe": comb(st["uefa"]), "domestic_cup": comb(st["cup"])}
def future(s, team, league, season, at):
    if league not in REDO: return s.known_future(team, league, season, at)
    keep = s.cup_season
    s.cup_season = lambda kickoff, l: season if any(f.kickoff == kickoff and year.get(f.match_id) == season[1] and team in f.sides for f in byleague[l]) else None
    try: return s.known_future(team, league, season, at)
    finally: s.cup_season = keep
def status(hist, team, league, season, at, fut):
    if fut is not None: return 1
    s = hist.schedule; keep = s.known_future; s.known_future = lambda *a: None
    try: return hist._status(team, league, season, at)
    finally: s.known_future = keep
byleague = defaultdict(list)
for f in sched._fixtures: byleague[f.league].append(f)
orig = sched.cup_season
cur = {}
real = CupResultHistory.__init__
new = CupResultHistory.__new__(CupResultHistory)
# 建一份按页分届的历史：只把 REDO 里那几项杯赛的键换掉
new.schedule = sched; new._leagues = old._leagues; new._history = {}
ev = defaultdict(list)
for key, (stamps, fx) in old._history.items():
    if key[-2] in REDO:
        for seen, f in zip(stamps, fx):
            y = year.get(f.match_id); ev[key[:-1] + (("页", y) if y else key[-1],)].append((seen, f))
    else: new._history[key] = (stamps, fx)
for key, v in ev.items():
    v.sort(key=lambda e: (e[0], e[1].key())); new._history[key] = ([x for x, _ in v], [f for _, f in v])
b = [(ctx(new, r, "home"), ctx(new, r, "away")) for r in use]
same = Counter(); by = Counter(); ex = []
for r, x, y in zip(use, a, b):
    for side, p, q in zip(("home", "away"), x, y):
        same[p == q] += 1
        if p != q:
            by[(r["league"], r["kickoff_utc"].year if hasattr(r["kickoff_utc"], "year") else str(r["kickoff_utc"])[:4], str(p["domestic_cup"]) + "→" + str(q["domestic_cup"]), str(p["europe"]) + "→" + str(q["europe"]))] += 1
            if len(ex) < 8: ex.append((r["match_id"], str(r["kickoff_utc"])[:10], r["league"], side, p, q))
print("一共比了几边", same); [print(k, n) for k, n in by.most_common(30)]; [print(*e) for e in ex]
for l in REDO: print(l, {y: (str(min(v)[0])[:10], str(max(v)[0])[:10], len(v)) for y, v in sorted(span[l].items()) if y >= 2021})
print("秒", round(time.time() - t, 1))
