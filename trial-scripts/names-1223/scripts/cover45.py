"""第 28 件：现在还挡着的场里，两边的接口球队现在认不认得；45 支都批了以后两边都认得的有几场。只读。
用法：cover45.py <pair189.json> <今天的 teams.jsonl> <45 条草稿>"""
import collections, json, sys
pair = json.load(open(sys.argv[1], encoding="utf-8")); d = json.load(open(sys.argv[3], encoding="utf-8"))
bound = set()
for line in open(sys.argv[2], encoding="utf-8"):
    tid, name, aliases = json.loads(line)
    for a in (json.loads(aliases) if isinstance(aliases, str) else aliases):
        if a.startswith("apif:") and ":team:" in a: bound.add(a)
want = {f"apif:{lg}:team:{k}" for lg, ent in d.items() for k in ent}
now = collections.Counter(); after = collections.Counter(); byl = collections.defaultdict(collections.Counter); stale = 0; unknown = set()
for x in pair:
    keys = [f"apif:{x['league']}:team:{s['id']}" for s in x["sides"]]
    for s, k in zip(x["sides"], keys):
        if bool(s["bound"]) != (k in bound): stale += 1
        if k not in bound and k not in want: unknown.add(k)
    a = sum(k in bound for k in keys); b = sum(k in bound or k in want for k in keys)
    now[a] += 1; after[b] += 1; byl[x["league"]][b] += 1
print("挡着的场", len(pair), "；12-23 的标记和今天的库不一样的队次", stale)
print("现在两边认得几边 → 场数", dict(sorted(now.items())))
print("45 支批了以后两边认得几边 → 场数", dict(sorted(after.items())))
print("按赛事（批了以后 2 边 / 1 边 / 0 边）", {lg: (c[2], c[1], c[0]) for lg, c in sorted(byl.items(), key=lambda kv: -sum(kv[1].values()))})
print("批了以后还不认得的接口球队（挡着的场里出现的）", len(unknown))
print("ok")
