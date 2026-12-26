"""积分榜样本自己能回答的事（不用库）：扣分在不在表里、一季几张表、表自己平不平、更新日子对不对得上这一季。只读。
用法 sample_facts.py <standings_probe.json> [细]"""
import json, sys
from collections import Counter, defaultdict
d = json.load(open(sys.argv[1], encoding="utf-8")); S = d["seasons"]; fine = len(sys.argv) > 2
asset = Counter((s["asset"]["tag"], s["asset"]["name"], s["asset"]["sha256"], s["asset"]["size"]) for s in S); print("附件", dict(asset))
# 1 扣分：积分 ≠ 3×胜＋平
ded = []
for s in S:
    for t in s["tables"]:
        for r in t["teams"]:
            x = r["points"] - (3 * r["win"] + r["draw"])
            if x: ded.append((s["league"], s["season"], t["group"], r["team_id"], r["name"], x, r["played"]))
keyed = defaultdict(set)
for l, se, g, tid, n, x, p in ded: keyed[l, se, tid].add(x)
print("积分≠3胜+平：行", len(ded), "队次", len(keyed), "季", len({(k[0], k[1]) for k in keyed}), "联赛", len({k[0] for k in keyed}))
print("  按差", sorted(Counter(min(v) for v in keyed.values()).items()))
print("  按联赛季", sorted(Counter((k[0], k[1]) for k in keyed).items()))
if fine:
    for row in sorted(ded): print("  ", row)
# 2 一季几张表
multi = [s for s in S if len(s["tables"]) > 1]
print("多张表的季", len(multi), sorted(Counter((s["league"], len(s["tables"])) for s in multi).items()))
for s in multi:
    sets = [frozenset(r["team_id"] for r in t["teams"]) for t in s["tables"]]
    allt = set().union(*sets); once = sum(1 for x in allt if sum(x in q for q in sets) == 1)
    best = {}
    for t in s["tables"]:
        for r in t["teams"]:
            best.setdefault(r["team_id"], []).append(r["played"])
    tie = sum(1 for v in best.values() if sorted(v)[-1] == (sorted(v)[-2] if len(v) > 1 else -1))
    if fine or s["season"] in ("2026", "2627"): print("  ", s["league"], s["season"], [(t["group"][:34], t["team_count"], max(r["played"] for r in t["teams"])) for t in s["tables"]], "队", len(allt), "只在一张表", once, "场次最多的并列", tie)
# 3 表自己平不平
unb = []
for s in S:
    for t in s["tables"]:
        T = t["teams"]; w = sum(r["win"] for r in T); l = sum(r["lose"] for r in T); gf = sum(r["goals_for"] for r in T); ga = sum(r["goals_against"] for r in T); dr = sum(r["draw"] for r in T)
        bad = [r["name"] for r in T if r["played"] != r["win"] + r["draw"] + r["lose"]]
        if w != l or gf != ga or dr % 2 or bad: unb.append((s["league"], s["season"], t["group"][:30], "胜-负", w - l, "进-失", gf - ga, "平", dr, "场次≠胜平负", len(bad)))
print("表自己不平的", len(unb))
for u in unb[: (80 if fine else 12)]: print("  ", u)
# 4 更新日子
odd = []
for s in S:
    ups = sorted({r["update"][:10] for t in s["tables"] for r in t["teams"] if r.get("update")})
    y = s["year"]
    if not ups: odd.append((s["league"], s["season"], "没有更新日子")); continue
    if not (y <= int(ups[-1][:4]) <= y + 1) or not (y <= int(ups[0][:4]) <= y + 1): odd.append((s["league"], s["season"], y, ups[0], ups[-1], len(ups)))
print("更新日子不在这一季年份里的", len(odd))
for o in odd: print("  ", o)
print("status", Counter(r["status"] for s in S for t in s["tables"] for r in t["teams"]))
print("description 个数", len({r["description"] for s in S for t in s["tables"] for r in t["teams"]}), "空的行", sum(1 for s in S for t in s["tables"] for r in t["teams"] if not r["description"]))
print("每张表队数", sorted(Counter(t["team_count"] for s in S for t in s["tables"]).items()))
