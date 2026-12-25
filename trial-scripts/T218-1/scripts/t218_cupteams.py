# 每个联赛的队（正式身份）在本国杯赛里有没有同一个身份的比赛：没有就说明杯赛那边记在另一个身份名下
import json, sqlite3, sys
from collections import defaultdict
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
pairs = dict(挪威杯=["挪超", "挪甲"], 瑞典杯=["瑞超", "瑞超甲"], 德国杯=["德甲", "德乙"], 法国杯=["法甲", "法乙"], 英格兰足总杯=["英超", "英冠"], 英足总杯=["英超", "英冠"], 西班牙国王杯=["西甲", "西乙"], 荷兰杯=["荷甲", "荷乙"], 葡萄牙杯=["葡超", "葡甲"], 意大利杯=["意甲", "意乙"], 日本天皇杯=["日职", "日乙"], 日天皇杯=["日职", "日乙"], 巴西杯=["巴甲"], 英联赛杯=["英超", "英冠"], 英锦标赛=["英甲", "英乙"], 日联赛杯=["日职", "日乙"], 韩国杯=["韩职", "韩职K2"])
t = defaultdict(lambda: defaultdict(set))
for l, y, h, a in con.execute("select league,substr(kickoff_utc,1,4),home_team_id,away_team_id from matches"): t[l][int(y)] |= {h, a}
names = {r[0]: r[1] for r in con.execute("select id,name from teams")}
print("杯赛", [l for l in t if "杯" in l])
for cup, leagues in pairs.items():
    if cup not in t: continue
    for l in leagues:
        if l not in t: continue
        row = []
        for y in (2023, 2024, 2025, 2026):
            L = t[l][y]; C = set().union(*(t[cup][z] for z in (y - 1, y, y + 1)))
            real = {x for x in L if not names[x].startswith("apif:team:")}
            row.append(f"{y}: {len(real & C)}/{len(real)}")
        print(cup, l, " ".join(row))
