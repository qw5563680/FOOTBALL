"""新目录里：乙和现在的规矩挑得不一样、又不是「2027 → 2026」的那几个赛事，把相关几季的起止日期打出来；再打那一个没有 start 的季。只读。
用法 odd_cases.py <apif-raw.json> <参照日期 YYYY-MM-DD>"""
import json, sys
rows = json.load(open(sys.argv[1], encoding="utf-8"))["response"]; ref = sys.argv[2]
for r in rows:
    ss = r["seasons"]
    for s in ss:
        if not s.get("start"): print("没有 start：", r["league"]["id"], r["league"]["name"], r["country"]["name"], s["year"], s.get("start"), s.get("end"), "当季" if s.get("current") else "")
    cur = sorted(s["year"] for s in ss if s.get("current") is True)
    st = sorted(s["year"] for s in ss if s.get("start") and s["start"] <= ref)
    if not cur or not st: continue
    b = max(st)
    if len(cur) == 1 and b != cur[0] and not (cur[0] == 2027 and b == 2026):
        show = [f'{s["year"]}:{s.get("start")}~{s.get("end")}{"*" if s.get("current") else ""}' for s in ss if s["year"] >= min(cur[0], b) - 0]
        print(r["league"]["id"], r["league"]["name"], "|", r["country"]["name"], "|", r["league"]["type"], "| 标的", cur[0], "乙取", b, "|", " ".join(show))
