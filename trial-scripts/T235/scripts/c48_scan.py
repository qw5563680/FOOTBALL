"""T235 写单时试做：在线上存着的全部覆盖清单里，找「前一个销售日的场次被列进缺口」的行，
并看它之前有没有哪一班给它出过正式预测。只读。
用法：c48_scan.py <放 coverage 的目录> <out.json>
"""

import json
import sys
from datetime import datetime
from pathlib import Path


def t(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


docs = []
for path in sorted(Path(sys.argv[1]).glob("*.json")):
    doc = json.loads(path.read_bytes())
    doc["_file"] = path.name
    docs.append(doc)
docs.sort(key=lambda d: d["generated_utc"])
seen = {}
for doc in docs:
    seen.setdefault(doc["run_id"], doc)
runs = sorted(seen.values(), key=lambda d: d["generated_utc"])
print("文件", len(docs), "；不同的班", len(runs), "；顶层键", sorted(k for k in runs[-1] if not k.startswith("_")))

formal_before = {}
for doc in runs:
    for group in ("jc", "jc_previous"):
        for day, rows in doc.get(group, {}).items():
            for row in rows:
                if row.get("formal") and row.get("match_id"):
                    formal_before.setdefault(row["match_id"], []).append(
                        (doc["generated_utc"], doc["run_id"], row.get("formal_forecast_path"))
                    )

found = []
with_previous = 0
for doc in runs:
    previous = doc.get("jc_previous", {})
    with_previous += bool(previous)
    for day, rows in previous.items():
        for row in rows:
            kickoff = row.get("kickoff_utc")
            earlier = [
                item
                for item in formal_before.get(row.get("match_id"), [])
                if item[0] < doc["generated_utc"] and kickoff and item[0] < kickoff
            ]
            found.append(
                {
                    "run_id": doc["run_id"],
                    "as_of_utc": doc["as_of_utc"],
                    "generated_utc": doc["generated_utc"],
                    "sale_day": day,
                    "match_id": row.get("match_id"),
                    "jc_num": row.get("jc_num"),
                    "league": row.get("league"),
                    "home": row.get("home"),
                    "away": row.get("away"),
                    "kickoff_utc": kickoff,
                    "kicked_off_before_generated": bool(kickoff) and t(kickoff) <= t(doc["generated_utc"]),
                    "reason": row.get("reason"),
                    "action": row.get("action"),
                    "earlier_formal_runs": len(earlier),
                    "last_earlier_formal": earlier[-1] if earlier else None,
                    "formal_model": doc.get("formal_model"),
                }
            )
json.dump(found, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("带「前一个销售日」那一组的班", with_previous, "；那一组里的行", len(found))
for item in found:
    print(
        item["generated_utc"][:16], item["run_id"], item["sale_day"], item["match_id"], item["league"],
        item["home"], "-", item["away"], "开球", (item["kickoff_utc"] or "")[:16],
        "算完前已开球" if item["kicked_off_before_generated"] else "算完时还没开球",
        "｜之前出过正式预测的班数", item["earlier_formal_runs"], "｜", item["reason"], "／", item["action"],
    )
