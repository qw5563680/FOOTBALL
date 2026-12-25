# 11-14 那份真目录里：还没开始的赛季，伤停开关是怎么标的；同一项赛事相邻两季的开关怎么变。只读。
# 用法：future_flags.py <11-14 的 apif-raw.json> <程序根目录>
import json
import sys
from collections import Counter

sys.path.insert(0, sys.argv[2] + "/src")
from zucai.league_registry import load_registry  # noqa: E402

doc = json.loads(open(sys.argv[1], "rb").read())
reg = load_registry()["providers"]["apif"]
day = "2026-11-14"
future = Counter()
pairs = Counter()
ours_future = []
for row in doc["response"]:
    code = str(row["league"]["id"])
    seasons = sorted(row["seasons"], key=lambda s: s["year"])
    for prev, cur in zip(seasons, seasons[1:]):
        pairs[(prev["coverage"]["injuries"], cur["coverage"]["injuries"])] += 1
    for s in seasons:
        if s["start"] > day:
            before = [p for p in seasons if p["year"] < s["year"]]
            last = before[-1]["coverage"]["injuries"] if before else None
            future[(last, s["coverage"]["injuries"])] += 1
            if code in reg:
                ours_future.append((reg[code]["config"]["league"], s["year"], s["start"], s["end"], "上一季", last, "这一季", s["coverage"]["injuries"]))
print("目录里一共", len(doc["response"]), "项赛事")
print("还没开始的赛季（开始日晚于 11-14）：（上一季的伤停开关, 这一季的）→ 几个", dict(future))
print("相邻两季的伤停开关（前一季, 后一季）→ 几对", dict(pairs))
print("我们登记的赛事里还没开始的赛季：")
for item in sorted(ours_future):
    print("  ", item)
cur = Counter()
for row in doc["response"]:
    code = str(row["league"]["id"])
    if code not in reg:
        continue
    for s in row["seasons"]:
        if s["start"] <= day <= s["end"]:
            cur[s["coverage"]["injuries"]] += 1
print("我们登记的赛事里 11-14 正在进行的赛季，伤停开关：", dict(cur))
