"""竞彩窗口挡下的那些场：涉及哪些接口球队、各自是哪一种（已有对照／试算名单里／都没有）、程序自己有没有出过候选。只读。
用法：teams.py <classify.json> <数据分支目录>"""
import collections, json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
cand = json.load(open(sys.argv[2] + "/state/alias_candidates/apif.json", encoding="utf-8"))
teams = {}
for x in d:
    for s in x["sides"]:
        k = (x["league"], s["id"])
        t = teams.setdefault(k, dict(name=s["name"], n=0, bound=s["bound"], t209=s["t209"], cand=(cand.get(x["league"]) or {}).get(s["id"])))
        t["n"] += 1
by = collections.defaultdict(collections.Counter)
for (lg, tid), t in teams.items():
    kind = "已有对照" if t["bound"] else "试算名单里" if t["t209"] else "都没有"
    by[lg][kind] += 1
    if kind == "都没有" and t["cand"]: by[lg]["都没有·程序出过候选(" + str(t["cand"].get("status")) + ")"] += 1
tot = collections.Counter()
for lg, c in sorted(by.items()):
    print(lg, dict(c)); tot.update(c)
print("合计 球队", len(teams), dict(tot))
print("试算名单里的那些归哪一节", collections.Counter(g[0][:16] for t in teams.values() if t["t209"] and not t["bound"] for g in t["t209"]).most_common())
