"""把 12-23 的 pair.json 只留现在还挡着的场。用法：filter_pair.py <csv> <pair.json> <输出>"""
import csv, json, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
held = {r["provider_match_id"] for r in rows if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全")}
old = json.load(open(sys.argv[2], encoding="utf-8"))
keep = [x for x in old if str(x["id"]) in held]
json.dump(keep, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False)
print("留下", len(keep), "键", sorted(keep[0].keys()))
