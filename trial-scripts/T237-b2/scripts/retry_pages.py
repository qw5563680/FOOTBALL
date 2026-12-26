"""重试按页那张表（apif_identity_retry.csv）：一共几行、用时合计；按班（run_id）分：几页、用时、结果。
用法 retry_pages.py <apif_identity_retry.csv>"""
import csv, sys
from collections import defaultdict
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
print("行", len(rows), "用时合计", round(sum(float(r["seconds"] or 0) for r in rows), 1), "有目标的页", sum(int(r["targets"] or 0) > 0 for r in rows))
by = defaultdict(list)
for r in rows: by[r["run_id"]].append(r)
for run, v in sorted(by.items()):
    print(run, "页", len(v), "秒", round(sum(float(r["seconds"] or 0) for r in v), 1), "有目标", sum(int(r["targets"] or 0) > 0 for r in v), "结果", sorted({r["outcome"] for r in v}), "日子", sorted({r["day"] for r in v}))
