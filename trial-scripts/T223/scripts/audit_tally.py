# T223 改前的数：入库审计（主文件＋分片）里，三类被挡各有多少场、多少条。只读。
import collections, csv, glob, itertools, json, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv"))
fx = collections.defaultdict(set); n = collections.Counter(); last = {}
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    ep, f, d = row["endpoint"], row["provider_fixture_id"], row["detail"]
    if row["outcome"] == "rejected":
        if d.startswith("事件时间须为非负"): k = ("events", "负分钟")
        elif d.startswith("阵容或球员重复"): k = (ep, "球员编号重复")
        elif d.startswith("事件 type 缺失"): k = ("events", "事件没有类型")
        elif d.startswith("端点球队 ID 不属于"): k = (ep, "球队编号不是主客")
        elif d.startswith("阵容名单字段缺失"): k = (ep, "首发空壳")
        else: k = (ep, "别的:" + (row["reason"] + "/" + d)[:26])
        fx[k].add(f); n[k] += 1
    if row["outcome"] in ("rejected", "ingested") and ep in ("lineups", "players"):
        key = (ep, f); cur = last.get(key)
        if cur is None or row["captured_utc"] >= cur[0]: last[key] = (row["captured_utc"], row["outcome"], d[:12])
for k in sorted(fx, key=lambda k: -len(fx[k]))[:16]: print(k, "场", len(fx[k]), "条", n[k])
dup_last = collections.Counter(ep for (ep, f), v in last.items() if v[1] == "rejected" and v[2].startswith("阵容或球员重复"))
print("最后一次还是「球员编号重复」被挡的：", dict(dup_last))
later_ok = collections.Counter(ep for (ep, f), v in last.items() if f in fx[(ep, "球员编号重复")] and v[1] == "ingested")
print("后来又收下了的：", dict(later_ok)); print("ok")
