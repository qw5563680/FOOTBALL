# 新模型算「杯赛进程」时也靠日期猜赛季：同一项杯赛、同一页上写的赛季，按日期猜会不会被拆成两季、或把两季并成一季
# t218_cupseason.py <root> <db> <seasons.json>
import json, sqlite3, sys
from collections import Counter, defaultdict
root, db, sj = sys.argv[1:4]
sys.path.insert(0, root + "/src")
import pandas as pd
from zucai.predict.goal_pricing import known_schedule as ks
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
page = json.load(open(sj))
s = ks.MotivationSchedule([], {}, {}, full_profile=True)
pair = defaultdict(Counter); kind = {}
for mid, league, k, st in con.execute("select match_id,league,kickoff_utc,status from matches where source='apif'"):
    p = page.get(mid)
    name = s.competition(league)
    if p is None or s.kind(name) not in ("cup", "uefa"): continue
    guess = s.cup_season(pd.Timestamp(k), name)
    pair[name][(p[1], guess, st)] += 1
bad = 0; tot = 0
for name, c in sorted(pair.items()):
    main = {}
    for (y, g, st), n in c.items(): main.setdefault(y, Counter())[g] += n
    split = {y: dict(g) for y, g in main.items() if len(g) > 1}
    back = defaultdict(Counter)
    for (y, g, st), n in c.items(): back[g][y] += n
    merged = {g: dict(y) for g, y in back.items() if len(y) > 1}
    n = sum(c.values()); tot += n
    off = sum(n - max(g.values()) for g in main.values() for n in [sum(g.values())])
    bad += off
    if split or merged: print(name, n, "拆开", split, "并到一起", merged)
print("杯赛", len(pair), "项", tot, "场；同一季里被猜成少数那一季的", bad)
