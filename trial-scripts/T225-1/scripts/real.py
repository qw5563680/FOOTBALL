"""#626 的对数函数，拿真的 178 季官方表（12-26 取的）对 12-21 的库：各种结论各多少季、标签认出多少。"""
import json, sys, time
from collections import Counter
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import standings_check as check
from zucai.standings_weekly import model_tables, _plan, mark_history, _notice
db, probe = Path(sys.argv[1]), Path(sys.argv[2]); t = time.time()
tables, names, labels = model_tables(db, utc("2026-12-27T00:00Z")); print("建表", round(time.time() - t), "秒", len(names), len(labels), flush=True)
pages = check.read_pages([probe], overlay=True); print(len(pages), "季，取表时刻", min(p["fetched_utc"] for p in pages), max(p["fetched_utc"] for p in pages), Counter(p.get("outcome") for p in pages))
doc = check.compare_all(pages, tables, names, labels, exceptions=check.read_exceptions()); print(doc["counts"], doc["problems"])
print("没认出", sum(r["local_name"] == "没认出" for s in doc["seasons"] for r in s["official"]), "共", sum(len(s["official"]) for s in doc["seasons"]))
for s in doc["seasons"]:
    if s["outcome"] != "一样": print(s["league"], s["season"], s["outcome"], s.get("reason", ""), [(r["local_name"], r["played"], r["points"], r["goals_for"], r["goals_against"]) for r in s["official"]][:4], [(r["name"], r["played"], r["points"], r["goals_for"], r["goals_against"]) for r in s["ours"]][:4], s.get("point_differences"))
now = utc("2027-01-01T09:00Z"); plan, missing = _plan(now); print("元旦那天取", len(plan), "季；没配的", missing); print(sorted((p["league"], p["season"]) for p in plan))
