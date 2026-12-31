"""接上名单以后的球队，找每一季刚升、刚降到这个联赛的（上一季在低／高一级踢满 10 场）。用法：moved.py <库> <merge.pkl> <出口>"""
import json, pickle, sqlite3, sys
from collections import Counter, defaultdict
info, res, names, move = pickle.load(open(sys.argv[2], "rb")); db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True); go = lambda t: move.get(t, t)
by = defaultdict(Counter)
for lg, h, a, day in db.execute("select league,home_team_id,away_team_id,substr(kickoff_utc,1,10) from matches where kickoff_utc>='2018-07-01' and kickoff_utc<'2025-08-01'"):
    y, m = int(day[:4]), int(day[5:7]); by[lg, "欧", y if m >= 7 else y - 1].update((go(h), go(a))); by[lg, "年", y].update((go(h), go(a)))
PAIRS = [("英冠", "英超", "欧"), ("英甲", "英冠", "欧"), ("德乙", "德甲", "欧"), ("德丙", "德乙", "欧"), ("法乙", "法甲", "欧"), ("荷乙", "荷甲", "欧"), ("葡甲", "葡超", "欧"), ("日乙", "日职", "年"), ("挪甲", "挪超", "年"), ("瑞典超甲", "瑞超", "年"), ("韩职K2", "韩职", "年")]
out = []
for low, up, kind in PAIRS:
    for s in (2023, 2024, 2025):
        for a, b, w in ((low, up, "刚升上来"), (up, low, "刚降下来")):
            x = [t for t, n in by[b, kind, s].items() if n >= 5 and by[a, kind, s - 1][t] >= 10 and by[b, kind, s - 1][t] < 5]
            if x and by[b, kind, s]: out.append(dict(what=f"{w} {a}→{b}", league=b, kind=kind, season=s, clubs=x)); print(out[-1]["what"], s, [names[t] for t in x])
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
