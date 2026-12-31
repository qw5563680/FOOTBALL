"""和每月战绩表同一套挑法：竞彩、开球前最后一版正式预测。列出要用的预测文件。"""
import json, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
D = sys.argv[1]; T = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")); B = timezone(timedelta(hours=8))
latest = {}
for l in open(D + "/scored.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r.get("validation_status") == "experimental_unadopted": continue
    k = r["match_id"]
    if k not in latest or T(r["generated_utc"]) > T(latest[k]["generated_utc"]): latest[k] = r
rows = [r for k, r in latest.items() if k.startswith("jc:")]
by = defaultdict(int)
for r in rows: by[T(r["kickoff_utc"]).astimezone(B).strftime("%Y-%m")] += 1
print(dict(by)); paths = sorted({r["forecast_path"] for r in rows}); print(len(paths)); open(D + "/paths.txt", "w").write("\n".join(paths) + "\n")
json.dump(rows, open(D + "/rows.json", "w", encoding="utf-8"), ensure_ascii=False)
