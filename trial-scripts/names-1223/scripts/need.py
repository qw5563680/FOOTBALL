"""把「像是竞彩那一场」的接口比赛按竞彩比赛归拢：一场竞彩比赛对上几场接口比赛；对得上唯一一场的，两边四支队各是什么情况。只读。
用法：need.py <pair.json> <输出 json>"""
import collections, json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
jc = collections.defaultdict(list); info = {}
allc = set()
for x in d:
    for c in x["cands"]:
        allc.add(c[0]); info[c[0]] = c
    for m in x["same"]: jc[m].append(x)
uniq = {m: v[0] for m, v in jc.items() if len(v) == 1}
multi = {m: v for m, v in jc.items() if len(v) > 1}
none = sorted(allc - set(jc))
print("竞彩比赛", len(allc), "唯一对上", len(uniq), "对上不止一场", len(multi), "没对上", len(none))
kinds = collections.Counter(); teams = {}
rows = []
for m, x in sorted(uniq.items()):
    ks = []
    for s in x["sides"]:
        k = "已有对照" if s["bound"] else "试算名单里" if s["t209"] else "都没有"
        ks.append(k); teams[(x["league"], s["id"])] = (k, s["name"])
    kinds[(x["status"] == "NS", tuple(sorted(ks)))] += 1
    rows.append(dict(jc=m, league=x["league"], kickoff=x["kickoff"], status=x["status"], score=x["score"], jc_home=info[m][2], jc_away=info[m][3], api=x["id"], api_home=x["sides"][0]["name"], api_away=x["sides"][1]["name"], kinds=ks, canon=[s["canonical"] or (s["t209"] and s["t209"][0][1]) for s in x["sides"]]))
json.dump(dict(uniq=rows, multi={m: [v["id"] for v in vs] for m, vs in multi.items()}, none=none), open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]): print(v, "还没踢" if k[0] else "踢完", k[1])
tk = collections.Counter(k for k, _ in teams.values())
print("唯一对上的那些场涉及球队", len(teams), dict(tk))
print("按赛事（都没有的队）", collections.Counter(lg for (lg, _), (k, _) in teams.items() if k == "都没有").most_common())
ok209 = [r for r in rows if all(k != "都没有" for k in r["kinds"])]
print("两边都不用新证据的场", len(ok209), collections.Counter(r["league"] for r in ok209).most_common())
for r in rows[:0]: print(r)
print("对上不止一场的", {m: (info[m][2], info[m][3], len(v)) for m, v in multi.items()})
print("没对上的", [(m, info[m][1][:10], info[m][2], info[m][3], info[m][4]) for m in none])
print("ok")
