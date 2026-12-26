"""竞彩卖过的这 6 个杯赛的比赛（9 月起）：有没有连上接口那一场；没连上的里，同一开球钟点有没有一场被「新别名未获核准」挡在库外。
用法 jc_side.py <apif_rejected_rows.csv> <matches.jsonl>"""
import csv, json, sys
from collections import Counter, defaultdict
KEY = "新别名未获核准"; CUPS = ("西国王杯", "日联赛杯", "英足总杯", "德国杯", "英联赛杯", "意大利杯")
db = [json.loads(l) for l in open(sys.argv[2], encoding="utf-8")]
have = {m[0] for m in db}
blocked = defaultdict(set)
for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")):
    if KEY in r["reason"] and "apif:" + r["provider_match_id"] not in have:
        blocked[(r["league"], r["kickoff_utc"][:16])].add(r["provider_match_id"])
print("库外被挡的（赛事, 钟点）", len(blocked), "场次", sum(len(v) for v in blocked.values()))
out = Counter(); ex = []
for m in db:
    if m[1] != "jc" or m[2] not in CUPS or m[5] < "2026-09-01": continue
    linked = bool(m[10])
    hit = (m[2], m[5][:16]) in blocked
    out[(m[2], "连上" if linked else ("没连上·同钟点有被挡的" if hit else "没连上·别的原因"))] += 1
    if not linked and hit: ex.append((m[5][:16], m[2], m[0], m[7]))
for k in sorted(out): print("  ", k, out[k])
print("没连上、同钟点有被挡的：", len(ex)); [print("   ", e) for e in sorted(ex)[:14]]
