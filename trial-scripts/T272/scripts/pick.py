"""第 27 件：没登记的世界级赛事里，成年男队、2023 年以后还踢过的，几个赛事几个赛季。用法：pick.py <world.json> <目录 json>"""
import json, re, sys
W = json.load(open(sys.argv[1])); raw = json.load(open(sys.argv[2])); rows = raw["response"] if isinstance(raw, dict) else raw
S = {r["league"]["id"]: r["seasons"] for r in rows}
bad = re.compile(r"Women|Femen|U1\d|U2\d|Youth|Olympics|Pre-Olympic|Games|She|Algarve|Kings World|W Champions|Viareggio|Revello|COTIF", re.I)
no = {1039, 910, 914, 940}
left = [r for r in W if r["have"] is None]; kids = [r for r in left if bad.search(r["name"]) or r["id"] in no]; men = [r for r in left if r not in kids]
print("没登记", len(left), "女子、青年、运动会", len(kids), "成年男队", len(men))
now = []; old = []
for r in men:
    ss = [s for s in S[r["id"]] if s["end"] >= "2023-01-01"]
    (now if ss else old).append((r["id"], r["name"], [s["year"] for s in ss], sum(s["coverage"]["fixtures"]["events"] for s in ss), sum(s["coverage"]["fixtures"]["statistics_fixtures"] for s in ss)))
print("2023 年以后踢过的", len(now), "个，赛季", sum(len(x[2]) for x in now), "；早就停办的", len(old), [x[1] for x in old])
for x in now: print(*x)
print("分到女子、青年、运动会里的：", "；".join(r["name"] for r in kids))
