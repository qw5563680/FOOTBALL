"""核「按条看」和「先按年份并表」差在哪：照补正一的规矩两种写法各挑一遍。用法 picks_check.py <apif-raw.json> <apif-meta.json>"""
import json, sys
from datetime import date
rows = json.load(open(sys.argv[1], encoding="utf-8"))["response"]
ref = date.fromisoformat(json.load(open(sys.argv[2], encoding="utf-8"))["fetched_at_utc"][:10])
def ok(s):
    try: return date.fromisoformat(s["start"]) <= ref
    except (TypeError, ValueError): return False
def rule(seasons):
    fl = sorted({s["year"] for s in seasons if s.get("current") is True})
    if not fl: return None
    st = [y for y in fl if any(s["year"] == y and ok(s) for s in seasons)]
    if st: return max(st)
    prev = [s["year"] for s in seasons if s["year"] < min(fl)]
    return max(prev) if prev else min(fl)
diff = []
for r in rows:
    a = rule(r["seasons"])
    merged = list({s["year"]: s for s in r["seasons"]}.values())
    b = rule(merged)
    if a != b: diff.append((r["league"]["id"], a, b))
print("两种写法挑得不一样的", diff)
