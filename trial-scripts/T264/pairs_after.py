"""装完队名以后，还有哪些像同一场存了两行。用法：pairs_after.py <仓库> <数据提交> <state.json> <results.jsonl>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha, st, rs = sys.argv[1:5]
def t(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
S = json.load(open(st, encoding="utf-8")); T = {int(k): v for k, v in S["teams"].items()}
M = {r[0]: dict(id=r[0], src=r[1], lg=r[2], h=r[3], a=r[4], ko=t(r[5]), st=r[7], cp=r[10]) for r in S["matches"]}
R = {r[0]: tuple(r[1:3]) for r in map(json.loads, open(rs, encoding="utf-8"))}
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
    return x
for line in subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/result_source_links.jsonl"], check=True, capture_output=True, text=True).stdout.splitlines():
    ids = [v for v in json.loads(line) if isinstance(v, str) and v in M]
    for x in ids[1:]: parent[find(ids[0])] = find(x)
for m in M.values():
    if m["cp"] in M: parent[find(m["id"])] = find(m["cp"])
F = [m for m in M.values() if m["id"] in R]
by = collections.defaultdict(list)
for m in F: by[frozenset((m["h"], m["a"]))].append(m)
def name(i): return T.get(i, "?")
c = collections.Counter(); show = []
for g in by.values():
    g.sort(key=lambda m: m["ko"])
    for i, x in enumerate(g):
        for y in g[i + 1:]:
            gap = (y["ko"] - x["ko"]).total_seconds() / 3600
            if gap > 48: break
            if find(x["id"]) == find(y["id"]): continue
            same = R[x["id"]] == R[y["id"]] if x["h"] == y["h"] else R[x["id"]] == R[y["id"]][::-1]
            key = ("开球一样" if gap == 0 else "3 小时内" if gap <= 3 else "3 到 48 小时", "同主客" if x["h"] == y["h"] else "主客相反", "同分" if same else "不同分", "+".join(sorted({x["lg"], y["lg"]})), "/".join(sorted((x["src"], y["src"]))))
            c[key] += 1; show.append((key, x, y, gap))
print("同两支队：", sum(c.values()))
for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])): print("  ", v, *k)
print("—— 三小时内的、和像同一场的逐场")
for key, x, y, gap in sorted(show, key=lambda z: z[1]["ko"]):
    if gap <= 3 or (key[2] == "同分" and key[3] not in ("美职", "国际友谊赛")):
        print("  ", x["id"], x["lg"], name(x["h"]), name(x["a"]), str(x["ko"])[:16], R[x["id"]], "|", y["id"], y["lg"], name(y["h"]), name(y["a"]), str(y["ko"])[:16], R[y["id"]])
one = {}
bt = collections.defaultdict(list)
for m in F:
    for s in ("h", "a"): bt[m[s]].append(m)
for g in bt.values():
    g.sort(key=lambda m: m["ko"])
    for i, x in enumerate(g):
        for y in g[i + 1:]:
            if (y["ko"] - x["ko"]).total_seconds() >= 3 * 3600: break
            if find(x["id"]) != find(y["id"]) and frozenset((x["h"], x["a"])) != frozenset((y["h"], y["a"])): one[tuple(sorted((x["id"], y["id"])))] = (x, y)
print("只有一支队相同、三小时内、都踢完：", len(one))
for x, y in sorted(one.values(), key=lambda p: p[0]["ko"]):
    print("  ", x["id"], x["lg"], name(x["h"]), name(x["a"]), str(x["ko"])[:16], R[x["id"]], "|", y["id"], y["lg"], name(y["h"]), name(y["a"]), str(y["ko"])[:16], R[y["id"]])
