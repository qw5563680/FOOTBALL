"""T235 写单时试做（接 c48_scan.py）：今天、明天两组里，没有正式预测、但更早的班给它出过正式预测的行。只读。
用法：c48_scan2.py <放 coverage 的目录> <out.json>
"""

import collections
import json
import sys
from pathlib import Path

runs = sorted((json.loads(p.read_bytes()) for p in Path(sys.argv[1]).glob("*.json")), key=lambda d: d["generated_utc"])
formal_before = collections.defaultdict(list)
found = []
for doc in runs:
    for day, rows in doc.get("jc", {}).items():
        for row in rows:
            key = row.get("match_id")
            if not key:
                continue
            kickoff = row.get("kickoff_utc")
            if row.get("formal"):
                continue
            earlier = [g for g, _ in formal_before[key] if kickoff and g < kickoff]
            if earlier:
                found.append(
                    {
                        "run_id": doc["run_id"], "as_of_utc": doc["as_of_utc"], "generated_utc": doc["generated_utc"],
                        "sale_day": day, "match_id": key, "league": row.get("league"), "home": row.get("home"),
                        "away": row.get("away"), "kickoff_utc": kickoff,
                        "kicked_off_before_generated": bool(kickoff) and kickoff <= doc["generated_utc"],
                        "kicked_off_before_as_of": bool(kickoff) and kickoff <= doc["as_of_utc"],
                        "reason": row.get("reason"), "action": row.get("action"),
                        "earlier_formal_runs": len(earlier), "last_earlier_formal": earlier[-1],
                    }
                )
    for group in ("jc", "jc_previous"):
        for day, rows in doc.get(group, {}).items():
            for row in rows:
                if row.get("formal") and row.get("match_id"):
                    formal_before[row["match_id"]].append((doc["generated_utc"], doc["run_id"]))
json.dump(found, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("今天、明天两组里：没有正式预测、但更早出过的行", len(found), "；涉及的班", len({f["run_id"] for f in found}), "；涉及的比赛", len({f["match_id"] for f in found}))
by = collections.Counter((f["generated_utc"][:10], f["reason"], f["action"], "算完前已开球" if f["kicked_off_before_generated"] else "算完时没开球") for f in found)
for key, n in sorted(by.items()):
    print(n, key)
