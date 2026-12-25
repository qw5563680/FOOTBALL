# 技术数据四样：每一场每一样，审计里最后一条回执是什么（收下／整份被挡／收下但有行被挡）。只读。
import collections, csv, glob, itertools, json, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv"))
last = {}; rowrej = collections.defaultdict(dict)
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    ep, f = row["endpoint"], row["provider_fixture_id"]
    if ep not in ("statistics", "events", "lineups", "players") or row["outcome"] not in ("rejected", "ingested"): continue
    key = (ep, f); stamp = row["captured_utc"]
    if row["outcome"] == "rejected" and row["reason"] == "解析拒绝":
        rowrej[key].setdefault(stamp, set()).add(row["detail"][:14]); continue
    if row["outcome"] == "ingested" and row["record_key"].startswith("capture:"): continue  # 同一份回答再来一次，不算新读
    cur = last.get(key)
    if cur is None or stamp >= cur[0]:
        rej = 0
        if row["outcome"] == "ingested":
            try: rej = json.loads(row["detail"]).get("rejected") or 0
            except Exception: rej = -1
        last[key] = (stamp, row["outcome"], (row["reason"] + "/" + row["detail"])[:30] if row["outcome"] == "rejected" else ("有行被挡" if rej else "干净"))
c = collections.Counter()
for (ep, f), (stamp, outcome, what) in last.items():
    if outcome == "ingested" and what == "有行被挡":
        why = "、".join(sorted(rowrej.get((ep, f), {}).get(stamp, {"?"})))
        c[(ep, "收下但有行被挡", why)] += 1
    elif outcome == "ingested": c[(ep, "收下")] += 1
    else: c[(ep, "整份被挡", what)] += 1
for k, v in sorted(c.items(), key=lambda x: (x[0][0], -x[1])): 
    if v >= 1 and not (k[1] == "整份被挡" and v < 3): print(k, v)
print("ok")
