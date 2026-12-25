"""第 28 件重数：现在的挡在库外清单里，「竞彩窗口」那道关挡的有多少场、哪些联赛；和 12-23 备的 50 条对一下。只读。
用法：tally3.py <apif_identity_retry_targets.csv> <pair.json（12-23）>"""
import collections, csv, json, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
print("清单行数", len(rows), "outcome", collections.Counter(r["outcome"] for r in rows).most_common(8))
jcw = [r for r in rows if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全")]
print("竞彩窗口那道关挡的", len(jcw), "场（按接口编号去重", len({r["provider_match_id"] for r in jcw}), "）")
print("原因", collections.Counter(r["reason"][:28] for r in jcw).most_common(6))
print("联赛", collections.Counter(r["league"] for r in jcw).most_common(40))
old = json.load(open(sys.argv[2], encoding="utf-8"))
oldids = {str(x["id"]) for x in old}
newids = {r["provider_match_id"] for r in jcw}
print("12-23 那 %d 场里现在还挡着的 %d，已不在清单的 %d，新挡的 %d" % (len(oldids), len(oldids & newids), len(oldids - newids), len(newids - oldids)))
gone = [x for x in old if str(x["id"]) not in newids]
print("已不挡的按联赛", collections.Counter(x["league"] for x in gone).most_common(12))
new = [r for r in jcw if r["provider_match_id"] not in oldids]
for r in new[:12]: print("新挡", r["provider_match_id"], r["league"], r["kickoff_utc"][:16], r["run_id"], r["reason"][:40])
