"""看一场挡着的接口比赛和它旁边的竞彩行。只读。用法：one_case.py <重试名单 csv> <matches.jsonl> <teams.jsonl> <results.jsonl> <接口比赛号> <竞彩 match_id>"""
import csv, json, sys
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")) if r["provider_match_id"] == sys.argv[5]]
for r in rows: print("重试名单：", {k: (v[:60] if isinstance(v, str) else v) for k, v in r.items() if k not in ("raw_sha256", "global_sha256")})
names = {}
for l in open(sys.argv[3], encoding="utf-8"):
    t = json.loads(l); names[t[0]] = t[1]
res = {}
for l in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(l); res[r[0]] = r[1:3]
want = {sys.argv[6], "apif:" + sys.argv[5]}
ko = None
ms = [json.loads(l) for l in open(sys.argv[2], encoding="utf-8")]
for m in ms:
    if m[0] in want:
        print("比赛行：", m[0], m[1], m[2], names.get(m[3]), "对", names.get(m[4]), m[5], "状态", m[7], "连着", m[10], "比分", res.get(m[0]))
        if m[0] == sys.argv[6]: ko, lg = m[5], m[2]
if ko:
    print("同赛事同一天的行：")
    for m in ms:
        if m[2] == lg and m[5][:10] == ko[:10]:
            print("   ", m[0], m[1], names.get(m[3]), "对", names.get(m[4]), m[5][:16], m[7], res.get(m[0]))
