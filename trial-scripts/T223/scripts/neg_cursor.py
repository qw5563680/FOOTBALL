# 审计里有负分钟牌被挡的 951 场：补采进度里事件这一样记成什么。只读。
import collections, csv, glob, itertools, json, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv"))
neg = {}
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    if row["endpoint"] == "events" and row["outcome"] == "rejected" and row["detail"].startswith("事件时间须为非负"):
        neg[row["provider_fixture_id"]] = max(neg.get(row["provider_fixture_id"], ""), row["captured_utc"])
print("审计里有负分钟牌被挡的比赛", len(neg))
out = collections.defaultdict(dict)
for p in glob.glob(sys.argv[3] + "/*.json"):
    for k, v in json.load(open(p, encoding="utf-8")).items():
        parts = k.split(":")
        if len(parts) >= 6 and parts[3] == "events" and parts[4] in neg: out[parts[4]][parts[5]] = (v.get("outcome"), v.get("errors"))
c = collections.Counter()
for f in neg:
    o = out.get(f)
    c["补采进度里没有这场" if not o else " / ".join(sorted("%s=%s" % (ph, x[0]) for ph, x in o.items()))] += 1
print(sorted(c.items(), key=lambda x: -x[1])[:10])
held = {r["fixture"] for r in json.load(open(sys.argv[4], encoding="utf-8")) if r["endpoint"] == "events"}
print("其中在日报出错待核名单里", len(set(neg) & held), "不在", len(set(neg) - held))
import datetime
print("不在名单里的：最后一次被挡的日期", collections.Counter(neg[f][:10] for f in set(neg) - held).most_common(6))
print("ok")
