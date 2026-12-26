"""样本里有没有「给的不是这一季的表」：同一联赛两季的表逐行一样的；每季的队数、场次、更新日子。只读。
用法 wrong_season.py <standings_probe.json> [联赛]"""
import json, sys
from collections import defaultdict
d = json.load(open(sys.argv[1], encoding="utf-8")); only = sys.argv[2] if len(sys.argv) > 2 else None
by = defaultdict(list)
for s in d["seasons"]: by[s["league"]].append(s)
def sig(s): return tuple(sorted((r["team_id"], r["played"], r["points"], r["goals_for"], r["goals_against"]) for t in s["tables"] for r in t["teams"]))
dup = []
for lg, v in by.items():
    for i in range(len(v)):
        for j in range(i + 1, len(v)):
            if sig(v[i]) == sig(v[j]): dup.append((lg, v[i]["season"], v[j]["season"]))
            else:
                a, b = set(sig(v[i])), set(sig(v[j]))
                if len(a & b) >= 3: dup.append((lg, v[i]["season"], v[j]["season"], "有", len(a & b), "行一样"))
print("两季的表一样或部分一样的", dup)
for lg, v in by.items():
    if only and lg != only: continue
    if not only: continue
    for s in v:
        ups = sorted({r["update"][:10] for t in s["tables"] for r in t["teams"]})
        print(lg, s["season"], "年", s["year"], "表", len(s["tables"]), "队", sum(t["team_count"] for t in s["tables"]), "场次", sorted({r["played"] for t in s["tables"] for r in t["teams"]})[-3:], "更新", ups[0], ups[-1], "头名", s["tables"][0]["teams"][0]["name"], s["tables"][0]["teams"][0]["points"])
