"""第 28 件：真挡着的场（重试名单上竞彩窗口那道关「挡下」，去掉库里已经有比分或已连上竞彩的旧记录）里，45 支批了以后两边都认得的有几场。只读。
用法：cover45b.py <pair189.json> <重试名单 csv> <matches.jsonl> <results.jsonl> <result_source_links.jsonl> <teams.jsonl> <45 条草稿>"""
import collections, csv, json, sys
pair = json.load(open(sys.argv[1], encoding="utf-8"))
rows = {r["provider_match_id"]: r for r in csv.DictReader(open(sys.argv[2], encoding="utf-8", newline=""))}
ms = {}
for l in open(sys.argv[3], encoding="utf-8"):
    m = json.loads(l)
    if m[1] == "apif": ms[m[0]] = m
res = {json.loads(l)[0] for l in open(sys.argv[4], encoding="utf-8")}
links = collections.defaultdict(set)
for l in open(sys.argv[5], encoding="utf-8"):
    r = json.loads(l); links[r[0]].add(r[1]); links[r[1]].add(r[0])
bound = set()
for l in open(sys.argv[6], encoding="utf-8"):
    tid, name, aliases = json.loads(l)
    for a in (json.loads(aliases) if isinstance(aliases, str) else aliases):
        if a.startswith("apif:") and ":team:" in a: bound.add(a)
d = json.load(open(sys.argv[7], encoding="utf-8")); want = {f"apif:{lg}:team:{k}" for lg, ent in d.items() for k in ent}
real = []; stale = collections.Counter()
for x in pair:
    k = "apif:" + str(x["id"]); m = ms.get(k)
    if m is not None and (k in res or links.get(k) or m[10]): stale["库里有比分" if k in res else "已连上竞彩"] += 1; continue
    real.append((x, "库里没有" if m is None else "库里有一行没比分"))
print("189 行里其实已经好了的旧记录", dict(stale), "；真挡着的", len(real), dict(collections.Counter(s for x, s in real)))
print("真挡着的最后一次是哪班试的", collections.Counter(rows[str(x["id"])]["run_id"] for x, s in real).most_common(3))
now = collections.Counter(); after = collections.Counter(); same = collections.Counter(); byl = collections.defaultdict(collections.Counter); unk = {}
for x, s in real:
    keys = [f"apif:{x['league']}:team:{t['id']}" for t in x["sides"]]
    a = sum(k in bound for k in keys); b = sum(k in bound or k in want for k in keys)
    now[a] += 1; after[b] += 1; same[(b, bool(x["same"]))] += 1; byl[x["league"]][b] += 1
    for k, t in zip(keys, x["sides"]):
        if k not in bound and k not in want: unk[k] = bool(t.get("t209"))
print("现在认得几边", dict(sorted(now.items())), "；45 支批了以后", dict(sorted(after.items())))
print("（批后认得几边, 和竞彩某场同开球同比分）", dict(sorted(same.items())))
print("按赛事（批后 2 边, 1 边, 0 边）", {lg: (c[2], c[1], c[0]) for lg, c in sorted(byl.items(), key=lambda kv: -sum(kv[1].values()))})
print("批后还不认得的队", len(unk), "其中 12-23 试算名单（杯赛）里的", sum(unk.values()))
print("ok")
