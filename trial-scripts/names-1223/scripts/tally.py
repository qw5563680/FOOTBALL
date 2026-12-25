import collections, csv, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
print("重试清单行", len(rows), "不同比赛", len({r["provider_match_id"] for r in rows}))
c = collections.Counter((r["outcome"], r["reason"][:28]) for r in rows)
for k, v in c.most_common(14): print(v, k)
jcw = [r for r in rows if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全")]
ids = {r["provider_match_id"] for r in jcw}
print("竞彩窗口两类 行", len(jcw), "场", len(ids), "原件", len({r["raw_sha256"] for r in jcw}), "运行", sorted({r["run_id"] for r in jcw})[:6])
print(collections.Counter(r["league"] for r in {r["provider_match_id"]: r for r in jcw}.values()).most_common())
held = list(csv.DictReader(open(sys.argv[2], encoding="utf-8", newline="")))
print("held_unbound 行", len(held), "场", len({r["provider_match_id"] for r in held}), collections.Counter(r["reason"][:20] for r in held).most_common(4))
print("两边都有的场", len(ids & {r["provider_match_id"] for r in held}))
print("样例", [(r["reason"][:80]) for r in jcw if r["reason"].startswith("jc")][:2])
