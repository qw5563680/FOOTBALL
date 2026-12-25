# 事件端点有行被拒的比赛：审计里其余事件到底进没进库。只读。
import collections, csv, json, sys
csv.field_size_limit(10**9)
held = json.load(open(sys.argv[1], encoding="utf-8"))
want = {r["fixture"] for r in held if r["endpoint"] == "events"}
rej = collections.defaultdict(collections.Counter); ing = collections.defaultdict(list)
import glob, itertools
files = [sys.argv[2]] + sorted(glob.glob(sys.argv[3] + "/*.csv"))
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    f = row["provider_fixture_id"]
    if row["endpoint"] != "events" or f not in want: continue
    if row["outcome"] == "rejected": rej[f][(row["reason"], row["detail"][:40])] += 1
    elif row["outcome"] == "ingested":
        try: d = json.loads(row["detail"])
        except Exception: d = {}
        ing[f].append((len(d.get("valid_keys") or d.get("record_keys") or []), d.get("rejected"), d.get("inserted")))
print("出错待核里事件端点的比赛", len(want))
print("审计里有「入库」行的", sum(1 for f in want if ing[f]), "其中有效事件数>0 的", sum(1 for f in want if any(x[0] > 0 for x in ing[f])))
print("审计里没有「入库」行的", sum(1 for f in want if not ing[f]))
reasons = collections.Counter()
for f in want:
    for k in rej[f]: reasons[k] += 1
print("被拒的行的原因（按比赛数）", reasons.most_common(8))
tot_valid = sum(max((x[0] for x in ing[f]), default=0) for f in want); tot_rej = sum(max((x[1] or 0 for x in ing[f]), default=0) for f in want)
print("这些比赛进库的有效事件合计", tot_valid, "每场被拒行数合计（取各次最大）", tot_rej)
noing = sorted(f for f in want if not ing[f])[:8]; print("没有入库行的例子", noing, [list(rej[f].items())[:2] for f in noing[:3]])
print("ok")
