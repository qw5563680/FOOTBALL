# 有负分钟牌被挡、补采进度里却记「ok」的比赛：看进度那条记录的全部字段，再看审计里这场事件的各条回执。只读。
import collections, csv, glob, itertools, json, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv"))
neg = {}; rec = collections.defaultdict(list)
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    if row["endpoint"] != "events": continue
    f = row["provider_fixture_id"]
    if row["outcome"] == "rejected" and row["detail"].startswith("事件时间须为非负"): neg[f] = max(neg.get(f, ""), row["captured_utc"])
    if row["outcome"] in ("ingested", "rejected"): rec[f].append((row["captured_utc"], row["outcome"], row["reason"], row["record_key"], row["detail"][:70], row["raw_location"][:40]))
cur = {}
for p in glob.glob(sys.argv[3] + "/*.json"):
    for k, v in json.load(open(p, encoding="utf-8")).items():
        parts = k.split(":")
        if len(parts) >= 6 and parts[3] == "events" and parts[4] in neg: cur[(parts[4], parts[5])] = v
ok = [(k, v) for k, v in cur.items() if v.get("outcome") == "ok"]
print("记 ok 的", len(ok), "字段", collections.Counter(tuple(sorted(v)) for _, v in ok).most_common(2))
print("rejected_rows 分布", collections.Counter(v.get("rejected_rows") for _, v in ok).most_common(5))
kinds = collections.Counter()
for (f, ph), v in ok:
    rows = sorted(rec[f]); last_ing = [r for r in rows if r[1] == "ingested"]
    lastrej = neg[f]; later_clean = any(r[0] > lastrej and '"rejected": 0' in r[4] for r in last_ing)
    src = collections.Counter(("批量" if "stats-fixture-batch" in r[5] or "release:" in r[5] else "别的") for r in rows)
    kinds[("最后一次被挡之后又有干净的回执" if later_clean else "最后一次还是被挡", "来源前缀", tuple(sorted({r[5].split(":")[0] for r in rows})))] += 1
for k, v in kinds.most_common(6): print(k, v)
(f, ph), v = ok[0]; print("例", f, ph, json.dumps(v, ensure_ascii=False)[:400]); 
for r in sorted(rec[f])[-4:]: print("   ", r)
print("ok")
