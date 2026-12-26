"""数「新别名未获核准」挡掉的行：几行、几场、按赛事、库里有没有、踢没踢、几个标签；重试清单里有几场。
用法 blocked.py <apif_rejected_rows.csv> <matches.jsonl> <apif_identity_retry_targets.csv> <现在的 UTC 时间 ISO>"""
import csv, json, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
KEY = "新别名未获核准"
now = datetime.fromisoformat(sys.argv[4].replace("Z", "+00:00"))
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")) if KEY in r["reason"]]
have = set()
status = {}
for line in open(sys.argv[2], encoding="utf-8"):
    m = json.loads(line); have.add(m[0]); status[m[0]] = m[7]
by = defaultdict(list)
for r in rows: by[r["provider_match_id"]].append(r)
print("行", len(rows), "场", len(by))
labels = Counter(r["reason"].split("：", 1)[1] for r in rows)
print("标签（去重）", len(labels))
missing = [k for k in by if "apif:" + k not in have]
present = [k for k in by if "apif:" + k in have]
print("库里没有", len(missing), "库里有", len(present), "；库里有的那些的状态", dict(Counter(status["apif:" + k] for k in present)))
def ko(k): return datetime.fromisoformat(by[k][0]["kickoff_utc"])
print("没有的按赛事", dict(Counter(by[k][0]["league"] for k in missing).most_common()))
print("没有的：已过开球", sum(ko(k) <= now for k in missing), "还没踢", sum(ko(k) > now for k in missing))
fut = sorted(ko(k).isoformat()[:10] for k in missing if ko(k) > now)
print("还没踢的日子", fut[:1], "到", fut[-1:], )
print("没有的涉及标签", len({r["reason"].split("：", 1)[1] for k in missing for r in by[k]}))
print("全部按赛事（场）", dict(Counter(by[k][0]["league"] for k in by).most_common()))
print("有的按赛事", dict(Counter(by[k][0]["league"] for k in present).most_common()))
print("每场的行状态", dict(Counter(r["status"] for r in rows).most_common(6)))
tg = list(csv.DictReader(open(sys.argv[3], encoding="utf-8", newline="")))
hit = [t for t in tg if KEY in t["reason"]]
print("重试清单总行", len(tg), "这个原因的行", len(hit), "场", len({t["provider_match_id"] for t in hit}),
      "；71 场里在重试清单的", len(set(missing) & {t["provider_match_id"] for t in hit}),
      "；结果", dict(Counter(t["outcome"] for t in hit)))
kinds = Counter()
for lab in labels:
    kinds[lab.split(":")[1]] += 1
print("标签按赛事", dict(kinds.most_common()))
