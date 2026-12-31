"""一支队踢过的赛事分几类：有没有既踢国家队赛事、又踢俱乐部赛事的。只读。"""
import sqlite3, sys
from collections import defaultdict, Counter
from zucai.predict.goal_pricing.same_level_form import competition_kind
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
kinds, comps = defaultdict(Counter), defaultdict(Counter)
for league, h, a in db.execute("SELECT league,home_team_id,away_team_id FROM matches"):
    k = competition_kind(league)
    for t in (h, a): kinds[t][k] += 1; comps[t][league] += 1
names = dict(db.execute("SELECT id,name FROM teams"))
nat = {t for t, c in kinds.items() if c["national"]}
print("踢过国家队赛事的队", len(nat), "；其中还踢过俱乐部赛事的：")
for t in nat:
    club = {l: n for l, n in comps[t].items() if competition_kind(l) in ("league", "cup", "uefa")}
    if club: print("  ", t, names.get(t), dict(comps[t]))
print("踢过国家队赛事、也踢过「别的」的：", sum(1 for t in nat if kinds[t]["other"]), Counter(l for t in nat for l in comps[t] if competition_kind(l) == "other").most_common(12))
other = Counter()
for t, c in kinds.items():
    if set(c) == {"other"}:
        for l, n in comps[t].items(): other[l] += n
print("只踢「别的」的队在哪些赛事：", other.most_common(25))
print(Counter(competition_kind(l) for (l,) in db.execute("SELECT DISTINCT league FROM matches")))
print("国家队那一类的赛事：", sorted({l for (l,) in db.execute("SELECT DISTINCT league FROM matches") if competition_kind(l) == "national"}))
