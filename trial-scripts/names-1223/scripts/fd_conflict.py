"""重试名单上「fd 多来源赛果关系有身份冲突或多候选」的行：是哪支队、哪几场。只读。
用法：fd_conflict.py <重试名单 csv> <matches.jsonl> <teams.jsonl> <apif_fixture_index.jsonl>"""
import collections, csv, json, sys
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")) if r["outcome"] == "挡下" and r["reason"].startswith("fd 多来源赛果关系")]
names = {}
for l in open(sys.argv[3], encoding="utf-8"):
    t = json.loads(l); names[t[0]] = t[1]
ms = [json.loads(l) for l in open(sys.argv[2], encoding="utf-8")]
idx = collections.defaultdict(set)
for l in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(l); idx[(r[4], str(r[6]))].add(r[3])
print("行数", len(rows), collections.Counter((r["league"], r["kickoff_utc"][:4]) for r in rows).most_common())
# 挪超 2025：football-data 的比赛里，哪些没被索引连上
fd = [m for m in ms if m[1] == "fd" and m[2] == "挪超" and m[5][:4] == "2025"]
linked = idx[("挪超", "2025")]
miss = [m for m in fd if m[0] not in linked]
c = collections.Counter()
for m in miss: c[names.get(m[3])] += 1; c[names.get(m[4])] += 1
print("挪超 2025：fd 比赛", len(fd), "索引连上", sum(m[0] in linked for m in fd), "没连上", len(miss), "按队", c.most_common(4))
ks = collections.Counter(r["kickoff_utc"] for r in rows if r["league"] == "挪超")
fdk = collections.Counter(m[5] for m in miss)
print("挡下的 30 行开球时间和没连上的 fd 比赛对得上的", sum(1 for k in ks if k in fdk), "/", len(ks))
for r in rows:
    if r["league"] != "芬超": continue
    day = r["kickoff_utc"][:10]
    near = [(m[0][:34], m[1], m[5][11:16], names.get(m[3]), names.get(m[4]), m[7], m[10]) for m in ms if m[2] == "芬超" and m[5][:10] == day]
    print("芬超", r["provider_match_id"], r["kickoff_utc"][:16], r["run_id"], "当天库里的芬超比赛", len(near))
    for n in near[:6]: print("    ", n)
print("ok")
