"""两份目录里登记赛事的起止日变了哪些；新旧一天都不重叠的有几季；库里这一季的比赛有几场落在新日期外面。
用法：dates.py <旧目录> <新目录> <league_map.json> <仓库> <数据提交>"""
import json, subprocess, sys, collections
old, new, lm, repo, data = sys.argv[1:6]
def seasons(path):
    d = json.load(open(path, encoding="utf-8")); out = {}
    for r in d["response"]:
        for s in r["seasons"]: out.setdefault((r["league"]["id"], s["year"]), (s["start"], s["end"]))
    return out
a, b = seasons(old), seasons(new)
m = json.load(open(lm, encoding="utf-8")); 
def entries(x):
    if isinstance(x, dict):
        if "apif" in x and isinstance(x["apif"], (dict, list)): return x["apif"]
        for v in x.values():
            r = entries(v)
            if r is not None: return r
    return None
e = entries(m); reg = {}
for k, v in (e.items() if isinstance(e, dict) else ((str(r.get("code") or r.get("provider_code")), r) for r in e)):
    reg[int(k)] = (v.get("config") or {}).get("league") or v.get("league") or k
changed = [(k, a[k], b[k]) for k in a if k in b and k[0] in reg and a[k] != b[k]]
print("登记", len(reg), "起止变了", len(changed))
rows = collections.defaultdict(list)
p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{data}:state/matches.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
want = {reg[k[0]] for k, _, _ in changed}
for line in p.stdout:
    r = json.loads(line)
    if r[2] in want: rows[r[2]].append((r[5][:10], r[7]))
for (code, year), (s0, e0), (s1, e1) in sorted(changed):
    apart = e1 < s0 or s1 > e0
    inside = [d for d, st in rows[reg[code]] if s0 <= d <= e0]; lost = [d for d in inside if not s1 <= d <= e1]
    print(("不重叠 " if apart else "       "), reg[code], year, s0, e0, "→", s1, e1, "库里旧日期内", len(inside), "落在新日期外", len(lost))
