"""「都没有」的那些队：同一个接口队号在别的赛事有没有生效对照、在不在 T209 试算名单（别的赛事）里。只读。
用法：elsewhere.py <pair.json> <need.json> <主干目录> <输出 json>"""
import collections, json, re, sys
d = json.load(open(sys.argv[1], encoding="utf-8")); n = json.load(open(sys.argv[2], encoding="utf-8")); main = sys.argv[3]
alias = json.load(open(main + "/data/team_aliases/api_football.json", encoding="utf-8"))
ACTIVE = {"approved", "auto_verified"}
print("对照表里的状态", collections.Counter(e.get("status") for v in alias.values() for e in v.values()).most_common())
byid = collections.defaultdict(list)
for lg, v in alias.items():
    for tid, e in v.items():
        if e.get("status") in ACTIVE: byid[tid].append((lg, e.get("canonical")))
g = collections.defaultdict(list)
for line in open(main + "/docs/tasks/T209-trial/groups-48h.txt", encoding="utf-8"):
    m = re.match(r"apif:(\d+) (\S+) (\d+) (.+)$", line.strip())
    if m: g[m[1]].append((m[2], m[4]))
teams = {}
for x in d:
    for s in x["sides"]:
        if not s["bound"] and not s["t209"]:
            teams[(x["league"], s["id"])] = s["name"]
res = {}
for (lg, tid), name in teams.items():
    res[f"{lg}:{tid}"] = dict(name=name, alias=byid.get(tid, []), t209=g.get(tid, []))
json.dump(res, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
c = collections.Counter(); cl = collections.defaultdict(collections.Counter)
for k, v in res.items():
    kind = "别的赛事有生效对照" if v["alias"] else "别的赛事在试算名单里" if v["t209"] else "哪儿都没有"
    c[kind] += 1; cl[k.split(":")[0]][kind] += 1
print("全部「都没有」的队", len(res), dict(c))
for lg, v in sorted(cl.items()): print(lg, dict(v))
by = {x["id"]: x for x in d}
need = [r for r in n["uniq"] if any(k == "都没有" for k in r["kinds"])]
nt = {}
for r in need:
    for s in by[r["api"]]["sides"]:
        if not s["bound"] and not s["t209"]: nt[(r["league"], s["id"])] = res[f"{r['league']}:{s['id']}"]
c2 = collections.Counter("别的赛事有生效对照" if v["alias"] else "别的赛事在试算名单里" if v["t209"] else "哪儿都没有" for v in nt.values())
print("唯一对上的那 52 场里要证据的队", len(nt), dict(c2))
print("按赛事·哪儿都没有", collections.Counter(k[0] for k, v in nt.items() if not v["alias"] and not v["t209"]).most_common())
full = 0
for r in need:
    if all(s["bound"] or s["t209"] or nt[(r["league"], s["id"])]["alias"] or nt[(r["league"], s["id"])]["t209"] for s in by[r["api"]]["sides"]): full += 1
print("52 场里两队都在别处认得的", full)
print("例子", [(k, v["name"], v["alias"][:2]) for k, v in list(nt.items()) if v["alias"]][:6])
print("ok")
