"""主干的官方调整清单（league_adjustments.json）一条一行：种类、联赛、季、队和分数或比赛、生效时间。只读。
用法 adj_list.py <league_adjustments.json>"""
import json, sys
from collections import Counter
d = json.load(open(sys.argv[1], encoding="utf-8"))
rows = d if isinstance(d, list) else d.get("adjustments") or d
print("条数", len(rows), Counter(r["kind"] for r in rows))
for r in rows:
    if r["kind"] == "points": print("加减分", r["league"], r["season"], r["team"], r["points"], r.get("effective_utc"))
    else: print(r["kind"], r["league"], r["season"], r.get("match_id"), r.get("home"), r.get("away"), r.get("home_goals"), r.get("away_goals"), r.get("effective_utc"))
