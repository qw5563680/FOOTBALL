# T223 改前的数：四样技术数据里，每场每样「最后一次真的读」的回执有行被挡或整份被挡的，进度文件里现在记成什么。只读。
# 用法：requeue_count.py <审计主文件> <分片目录> <进度目录> <输出 json>
import collections, csv, glob, itertools, json, os, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv")); cdir = sys.argv[3]
EP = ("statistics", "events", "lineups", "players")
def short(d):
    for a, b in (("事件时间须为非负", "负分钟"), ("阵容或球员重复", "球员编号重复"), ("事件 type 缺失", "事件没有类型"), ("端点球队 ID 不属于", "球队编号不是主客"),
                 ("阵容名单字段缺失", "首发空壳"), ("供应商 ID 须为正整数", "球员没编号（老规矩）")):
        if d.startswith(a): return b
    return "别的:" + d[:16]
last = {}; rowrej = collections.defaultdict(lambda: collections.defaultdict(set))
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    ep, f = row["endpoint"], row["provider_fixture_id"]
    if ep not in EP or row["outcome"] not in ("rejected", "ingested"): continue
    key = (ep, f); stamp = row["captured_utc"]
    if row["outcome"] == "rejected" and row["reason"] == "解析拒绝":
        rowrej[key][stamp].add(short(row["detail"])); continue
    if row["outcome"] == "ingested" and row["record_key"].startswith("capture:"): continue
    cur = last.get(key)
    if cur is None or stamp >= cur[0]:
        if row["outcome"] == "ingested":
            rej = json.loads(row["detail"]).get("rejected") or 0
            last[key] = (stamp, "有行被挡" if rej else "干净", None)
        else:
            last[key] = (stamp, "整份被挡", short(row["detail"]))
cur = collections.defaultdict(list)
for name in sorted(os.listdir(cdir)):
    if not name.endswith(".json"): continue
    data = json.load(open(os.path.join(cdir, name), encoding="utf-8"))
    for k, e in (data.get("records") or data).items():
        if not isinstance(e, dict) or "outcome" not in e: continue
        p = k.split(":")
        if len(p) >= 6 and p[3] in EP: cur[(p[3], p[4])].append((p[5], e["outcome"], e.get("response_errors"), e.get("reason") or ""))
T223 = {"负分钟", "球员编号重复", "事件没有类型"}
table = collections.Counter(); out = []; hidden = []
for (ep, f), (stamp, what, why) in last.items():
    if what == "干净": continue
    reasons = rowrej[(ep, f)].get(stamp, set()) if what == "有行被挡" else {why}
    kind = "只有本单三样" if reasons and reasons <= T223 else ("含本单三样＋别的" if reasons & T223 else "别的原因")
    recs = cur.get((ep, f), [])
    states = sorted({("出错·待核" if o == "error" and (n or 0) >= 3 else "出错·还在重试" if o == "error" else o) for _, o, n, _ in recs}) or ["进度里没有"]
    table[(ep, what, kind, "/".join(sorted(reasons)) or "?", "+".join(states))] += 1
    if what == "有行被挡" and any(o == "ok" and ph == "history" for ph, o, _, _ in recs): hidden.append((ep, f, "/".join(sorted(reasons))))
    if reasons & T223: out.append(dict(endpoint=ep, fixture=f, stamp=stamp, what=what, reasons=sorted(reasons), cursor=recs))
for k, v in sorted(table.items(), key=lambda x: (x[0][0], x[0][2], -x[1])): print(v, "|", " | ".join(k))
json.dump(out, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False)
print("进度记着收下、最后一张真回执却有行被挡：", len(hidden), "样；场次", len({f for _, f, _ in hidden}), dict(collections.Counter((e, r) for e, _, r in hidden)))
json.dump(sorted(hidden), open(sys.argv[4] + ".hidden.json", "w", encoding="utf-8"), ensure_ascii=False)
held = {(o["endpoint"], o["fixture"]) for o in out if any(c[1] == "error" for c in o["cursor"])}
print("本单三样里进度记着出错的：", len(held), "样；场次", len({f for _, f in held}))
print("本单三样涉及", len(out), "样；场次", len({o["fixture"] for o in out})); print("ok")
