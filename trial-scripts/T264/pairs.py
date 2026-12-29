"""同一场存了几行：按已知的「同场证明」并组以后，还有哪些组像同一场。只读 git 里的存档。用法：pairs.py <仓库> <数据提交> <出口.json>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha, out = sys.argv[1:4]
def lines(p):
    return subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{p}"], check=True, capture_output=True, text=True).stdout.splitlines()
def t(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
teams = {r[0]: r[1] for r in map(json.loads, lines("teams.jsonl"))}
M = {}
for r in map(json.loads, lines("matches.jsonl")):
    M[r[0]] = dict(id=r[0], src=r[1], lg=r[2], h=r[3], a=r[4], ko=t(r[5]), st=r[7], cp=r[10])
R = {r[0]: tuple(r[1:5]) for r in map(json.loads, lines("results.jsonl"))}
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
    return x
links = 0
for r in map(json.loads, lines("result_source_links.jsonl")):
    ids = [v for v in r if isinstance(v, str) and v in M]
    for x in ids[1:]: parent[find(ids[0])] = find(x); links += 1
for m in M.values():
    if m["cp"] in M: parent[find(m["id"])] = find(m["cp"])
G = collections.defaultdict(list)
for k in M: G[find(k)].append(k)
print("比赛", len(M), "赛果", len(R), "并成组", len(G), "多行的组", sum(len(v) > 1 for v in G.values()), collections.Counter(len(v) for v in G.values()))
# 1. 同两支队（不分主客）、差 2 天以内，不在一组
by = collections.defaultdict(list)
for m in M.values(): by[frozenset((m["h"], m["a"]))].append(m)
same = []
for g in by.values():
    g.sort(key=lambda m: m["ko"])
    for i, x in enumerate(g):
        for y in g[i + 1:]:
            gap = (y["ko"] - x["ko"]).total_seconds() / 3600
            if gap > 48: break
            if find(x["id"]) != find(y["id"]): same.append((x, y, gap))
# 2. 有一支队相同、差 3 小时以内，不在一组，对手不同
bt = collections.defaultdict(list)
for m in M.values():
    for s in ("h", "a"): bt[m[s]].append(m)
one = []
for tid, g in bt.items():
    g.sort(key=lambda m: m["ko"])
    for i, x in enumerate(g):
        for y in g[i + 1:]:
            gap = (y["ko"] - x["ko"]).total_seconds() / 3600
            if gap >= 3: break
            if find(x["id"]) != find(y["id"]) and frozenset((x["h"], x["a"])) != frozenset((y["h"], y["a"])): one.append((x, y, gap, tid))
def row(x, y, gap):
    return dict(a=x["id"], b=y["id"], lga=x["lg"], lgb=y["lg"], ha=teams[x["h"]], aa=teams[x["a"]], hb=teams[y["h"]], ab=teams[y["a"]], koa=x["ko"].isoformat()[:16], kob=y["ko"].isoformat()[:16], gap=round(gap, 2), sta=x["st"], stb=y["st"], ra=R.get(x["id"]), rb=R.get(y["id"]))
res = dict(sha=sha, same=[row(*p) for p in same], one=[dict(row(*p[:3]), team=teams[p[3]]) for p in one])
json.dump(res, open(out, "w"), ensure_ascii=False)
def fin(p): return p["ra"] is not None and p["rb"] is not None
for name in ("same", "one"):
    ps = res[name]; f = [p for p in ps if fin(p)]
    print(name, "对子", len(ps), "两边都有比分", len(f), "比分一样", sum(p["ra"][:2] == p["rb"][:2] for p in f))
    c = collections.Counter((p["lga"] if p["lga"] == p["lgb"] else "+".join(sorted((p["lga"], p["lgb"]))), "/".join(sorted((p["a"].split(":")[0], p["b"].split(":")[0]))), "同分" if p["ra"][:2] == p["rb"][:2] else "不同分") for p in f)
    for k, v in c.most_common(45): print("   ", v, *k)
