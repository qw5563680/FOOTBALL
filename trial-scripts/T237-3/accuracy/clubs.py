"""找出每个赛季刚升级的队（上季在低一级踢满 10 场，这季在高一级踢满 5 场）。用法：clubs.py <库> <出口.json>。只读。"""
import json, sqlite3, sys
from collections import Counter, defaultdict
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
names = dict(db.execute("select id,name from teams"))
rows = db.execute("select m.league,m.home_team_id,m.away_team_id,substr(m.kickoff_utc,1,10) from matches m join results r using(match_id) where m.kickoff_utc>='2018-07-01' and m.kickoff_utc<'2025-08-01'").fetchall()
print("场", len(rows)); L = Counter(r[0] for r in rows); print([(k, v) for k, v in L.most_common(70)])
by = defaultdict(Counter)
for lg, h, a, d in rows:
    y, m = int(d[:4]), int(d[5:7]); by[lg, "欧", y if m >= 7 else y - 1].update((h, a)); by[lg, "年", y].update((h, a))
PAIRS = [("英冠", "英超", "欧"), ("英甲", "英冠", "欧"), ("英乙", "英甲", "欧"), ("德乙", "德甲", "欧"), ("德丙", "德乙", "欧"), ("法乙", "法甲", "欧"), ("意乙", "意甲", "欧"), ("西乙", "西甲", "欧"), ("荷乙", "荷甲", "欧"), ("葡甲", "葡超", "欧"), ("苏冠", "苏超", "欧"), ("日乙", "日职", "年"), ("挪甲", "挪超", "年"), ("瑞典超甲", "瑞超", "年"), ("韩职K2", "韩职", "年"), ("巴乙", "巴甲", "年")]
out = []
for low, up, kind in PAIRS:
    for s in range(2019, 2026):
        x = [t for t, n in by[up, kind, s].items() if n >= 5 and by[low, kind, s - 1][t] >= 10 and by[up, kind, s - 1][t] < 5]
        # 上一季还在高一级的不算
        if x: out.append(dict(low=low, up=up, kind=kind, season=s, clubs=x)); print(low, "→", up, s, [names[t] for t in x])
json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False)
