# 「是不是一年之内踢完的赛事」：程序现在按这一季目录窗口判；拿上几季的窗口、和存着的原件页上真实的日期比
import glob, json, sys
from collections import defaultdict
main, arc = sys.argv[1:3]
w = json.load(open(main + "/data/api_football/season_coverage.json"))["season_windows"]
lm = json.load(open(main + "/data/league_map.json"))["providers"]["apif"]
nm = lambda c: (lm.get(c, {}).get("config") or {}).get("league") or c
span = defaultdict(lambda: ["9", "0"])
for p in glob.glob(f"{arc}/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if p.endswith(".meta.json"): continue
    for g in json.load(open(p, encoding="utf-8"))["response"]:
        k = (str(g["league"]["id"]), g["league"]["season"]); d = g["fixture"]["date"][:10]; s = span[k]; s[0] = min(s[0], d); s[1] = max(s[1], d)
RULE = {292,113,103,244,253,169}
out = []
for c, years in w.items():
    ys = sorted(map(int, years)); last = ys[-1]
    same = lambda y: years[str(y)][0][:4] == years[str(y)][1][:4]
    past = [y for y in ys if y < last][-3:]
    prev = [same(y) for y in past]
    if last >= 2026 and past and same(last) != same(past[-1]):
        sp = span.get((c, last)); out.append((nm(c), last, years[str(last)], {y: years[str(y)] for y in past}, "原件页上", sp, "靠固定规则" if int(c) in RULE else ""))
for o in out: print(*o)
print(len(out))
