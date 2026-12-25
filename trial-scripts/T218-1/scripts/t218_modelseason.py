# 模型那边按日期猜赛季的两处（联赛 season_for、杯赛 cup_season）：和原件页上写的一不一样（所有赛事，按年）
import json, sqlite3, sys
from collections import Counter, defaultdict
root, db, sj = sys.argv[1:4]
sys.path.insert(0, root + "/src")
import pandas as pd
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.seasons import season_for
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
page = json.load(open(sj)); s = ks.MotivationSchedule([], {}, {}, full_profile=True)
g = defaultdict(lambda: defaultdict(Counter)); err = Counter()
for mid, league, k, st in con.execute("select match_id,league,kickoff_utc,status from matches where source='apif'"):
    p = page.get(mid)
    if p is None: continue
    t = pd.Timestamp(k); name = s.competition(league); kind = s.kind(name)
    try: v = s.cup_season(t, name) if kind in ("cup", "uefa") else season_for(t, league)
    except Exception as e: err[(league, type(e).__name__, str(e)[:40])] += 1; continue
    g[(kind, league)][p[1]][v] += 1
tot = Counter()
for (kind, league), ys in sorted(g.items()):
    odd = {y: dict(c) for y, c in sorted(ys.items()) if len(c) > 1}
    for y, c in odd.items():
        n = sum(c.values()) - max(c.values()); tot[(kind, "2023 年起" if y >= 2023 else "更早")] += n
    late = {y: c for y, c in odd.items() if y >= 2022}
    if late: print(kind, league, late)
print(dict(tot)); print(err.most_common(12))
