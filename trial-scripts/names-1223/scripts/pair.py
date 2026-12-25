"""竞彩窗口挡下的那些场：哪些真是竞彩卖的那一场（同开球、同比分），哪些只是同一时段的别的比赛。只读。
用法：pair.py <classify.json> <库> <输出 json>"""
import collections, json, sqlite3, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
db = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
res = {r[0]: (r[1], r[2]) for r in db.execute("select match_id, home_goals, away_goals from results where match_id like 'jc:%'")}
link = {r[0]: r[1] for r in db.execute("select match_id, counterpart_id from matches where source='jc'")}
def norm(t): return t.replace(".000000Z", "+00:00").replace("Z", "+00:00")
jcs = collections.defaultdict(list)
out = []
for x in d:
    same = []
    for c in x["cands"]:
        mid, ko, h, a, st, cp = c
        jcs[mid].append(x["id"])
        if norm(ko) == norm(x["kickoff"]) and (x["status"] == "NS" or (res.get(mid) is not None and list(res[mid]) == x["score"])):
            same.append(mid)
    x["same"] = same
    out.append(x)
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False)
print("涉及的竞彩比赛", len(jcs), "其中已经连上别的来源", sum(1 for m in jcs if link.get(m)), collections.Counter((link.get(m) or "没连")[:5] for m in jcs).most_common())
c = collections.Counter((x["status"] == "NS", len(x["same"])) for x in out)
print("（还没踢？, 同开球同比分的竞彩场数）", sorted(c.items()))
byl = collections.defaultdict(collections.Counter)
for x in out: byl[x["league"]]["像是竞彩那一场" if len(x["same"]) == 1 else "对上不止一场" if x["same"] else "不是竞彩卖的"] += 1
for k, v in sorted(byl.items()): print(k, dict(v))
hit = collections.Counter(m for x in out for m in x["same"])
print("被对上的竞彩比赛", len(hit), "被不止一场接口比赛对上", sum(v > 1 for v in hit.values()), "没被对上的竞彩比赛", len(set(jcs) - set(hit)))
print("ok")
