"""全库：开球时间已过（早于给定日期）、状态不是踢完、没有比分的行有多少；按来源、连没连上别的行、是不是在重试名单上分。只读。
用法：stale_sched.py <matches.jsonl> <results.jsonl> <result_source_links.jsonl> <teams.jsonl> <重试名单 csv> <截止日 YYYY-MM-DD>"""
import collections, csv, json, sys
cut = sys.argv[6]
res = {json.loads(l)[0] for l in open(sys.argv[2], encoding="utf-8")}
links = collections.defaultdict(set)
for l in open(sys.argv[3], encoding="utf-8"):
    r = json.loads(l); links[r[0]].add(r[1]); links[r[1]].add(r[0])
names = {}
for l in open(sys.argv[4], encoding="utf-8"):
    t = json.loads(l); names[t[0]] = t[1]
retry = {"apif:" + r["provider_match_id"]: (r["outcome"], r["reason"][:10]) for r in csv.DictReader(open(sys.argv[5], encoding="utf-8", newline=""))}
ms = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
pointed = {m[10] for m in ms if m[10]}
tab = collections.Counter(); lg = collections.Counter(); st = collections.Counter(); ex = []
for m in ms:
    if m[5][:10] >= cut or m[0] in res: continue
    st[(m[1], m[7])] += 1
    if m[7] == "finished": continue
    linked = bool(links.get(m[0])) or bool(m[10]) or m[0] in pointed
    prov = sum(str(names.get(x, "")).startswith(("apif:team:", "fdorg:team:")) for x in (m[3], m[4]))
    r = retry.get(m[0])
    k = (m[1], m[7], "连着别的行" if linked else "没连", "临时队 %d 边" % prov, ("重试名单：" + r[0]) if r else "不在重试名单")
    tab[k] += 1
    if not linked: lg[(m[1], m[2], m[5][:4])] += 1
    if not linked and prov < 2 and len(ex) < 8: ex.append((m[0], m[2], m[5][:10], names.get(m[3]), names.get(m[4]), m[7], r))
print("开球早于", cut, "、没有比分的行，按（来源, 状态）", dict(st))
for k, v in tab.most_common(16): print("  ", v, k)
print("没连上的，按（来源, 赛事, 年）前 14：", lg.most_common(14))
for e in ex: print("  例", e)
print("ok")
