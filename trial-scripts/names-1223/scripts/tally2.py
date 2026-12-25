import collections, csv, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
jcw = [r for r in rows if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全")]
c = collections.Counter()
for r in jcw: c[(r["league"], r["scope"], r["kickoff_utc"][:7], r["reason"][:4], r["run_id"])] += 1
for k, v in sorted(c.items()): print(v, k)
print(collections.Counter(r["raw_sha256"][:10] for r in jcw).most_common())
