"""被挡的 131 场里：库里有的 60 场，哪些还在重试清单上、库里状态和接口状态各是什么；库里没有的 71 场按接口状态、按月份。
用法 stuck.py <apif_rejected_rows.csv> <matches.jsonl> <apif_identity_retry_targets.csv>"""
import csv, json, sys
from collections import Counter, defaultdict
KEY = "新别名未获核准"
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")) if KEY in r["reason"]]
db = {}
for line in open(sys.argv[2], encoding="utf-8"):
    m = json.loads(line); db[m[0]] = m
by = defaultdict(list)
for r in rows: by[r["provider_match_id"]].append(r)
tg = {t["provider_match_id"]: t for t in csv.DictReader(open(sys.argv[3], encoding="utf-8", newline="")) if KEY in t["reason"]}
present = [k for k in by if "apif:" + k in db]; missing = [k for k in by if "apif:" + k not in db]
print("库里有、还在重试清单上的", len([k for k in present if k in tg]))
for k in sorted(present, key=lambda k: by[k][0]["kickoff_utc"]):
    if k in tg or db["apif:" + k][7] != "finished":
        m = db["apif:" + k]; last = by[k][-1]
        print("  ", k, m[2], "库:", m[7], m[5][:16], "| 接口最后一行:", last["status"], last["kickoff_utc"][:16], "| 重试", "在" if k in tg else "不在", "| 标签", last["reason"].split("：", 1)[1])
print("库里没有的 71 场：接口状态（每场最后一行）", dict(Counter(by[k][-1]["status"] for k in missing)))
print("按月份", dict(sorted(Counter(by[k][-1]["kickoff_utc"][:7] for k in missing).items())))
print("还没踢的（按赛事、日子）", sorted((by[k][-1]["league"], by[k][-1]["kickoff_utc"][:10]) for k in missing if by[k][-1]["status"] in ("NS", "TBD", "PST")))
print("重试清单这一原因：按 scope", dict(Counter(t["scope"] for t in tg.values())), "；不在被挡 131 场里的", len(set(tg) - set(by)))
print("重试清单最近 run_id", sorted({t["run_id"] for t in tg.values()})[-3:])
