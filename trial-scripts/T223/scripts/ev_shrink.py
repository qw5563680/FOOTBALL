# 有负分钟牌的比赛里，同一场先后几份回答的事件条数有没有变少（变少＝库里可能留着旧回答多出来的事件）
import collections, json, sys
d = sys.argv[1]; caps = collections.defaultdict(list)
for s in (0, 1):
    for l in open("%s/proto.%d.jsonl" % (d, s), encoding="utf-8"):
        r = json.loads(l)
        if r["k"][3] == "events" and r.get("ok"): caps[r["k"][2]].append((r["k"][0], r["k"][1], r["n"] + len(r["rej"]) + len(r["skip"]), r["neg"], r["st"]))
neg = {f for f, v in caps.items() if any(x[3] for x in v)}
c = collections.Counter(); ex = []
for f in neg:
    v = sorted(caps[f]); ns = [x[2] for x in v]
    c["份数=%d" % min(len(v), 4)] += 1
    if len(set(ns)) == 1: c["各份条数一样"] += 1 if len(v) > 1 else 0
    elif ns[-1] < max(ns): c["最后一份比之前少"] += 1; ex.append((f, ns))
    else: c["最后一份最多"] += 1
    if any(x[3] == 0 for x in v) : c["有的份没有负分钟牌"] += 1
print("有负分钟牌的比赛", len(neg), dict(sorted(c.items()))); print("例", ex[:6]); print("ok")
