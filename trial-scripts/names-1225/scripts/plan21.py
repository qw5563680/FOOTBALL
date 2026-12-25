"""第 3 件「不算」的 10 组 20 场＋德岛 apif:861751：列出每场、猜它在哪一份原件里（按赛事编号和年份），列要下的文件和大小。只读。
用法：plan21.py <认队清单 csv> <matches.jsonl> <teams.jsonl> <scopes.json> <catalogue.tsv> <out.json>"""
import csv
import json
import sys

revp, mp, tp, sp, catp, outp = sys.argv[1:7]
CODE = {"国际友谊赛": "10", "亚冠乙": "18", "法国杯": "66", "日天皇杯": "102"}
T = {}
for line in open(tp, encoding="utf-8"):
    r = json.loads(line)
    T[r[0]] = r[1]
rid = {v: k for k, v in T.items()}
groups = [(r["league"], r["provider_team_id"], r["canonical"], int(r["count"]), r["reason"]) for r in csv.DictReader(open(revp, encoding="utf-8", newline="")) if r["section"] == "rejected"]
assert len(groups) == 10 and sum(g[3] for g in groups) == 20, groups
want = {(lg, pid): [] for lg, pid, *_ in groups}
tok = None
for line in open(mp, encoding="utf-8"):
    r = json.loads(line)
    if r[1] != "apif":
        continue
    for lg, pid, *_ in groups:
        prov = rid["apif:team:" + pid]
        if r[2] == lg and prov in (r[3], r[4]):
            want[lg, pid].append(r)
    if r[0] == "apif:861751":
        tok = r
assert tok is not None and tok[2] == "日天皇杯"
for lg, pid, cn, n, _ in groups:
    assert len(want[lg, pid]) == n, (lg, pid, len(want[lg, pid]), n)
scopes = json.load(open(sp, encoding="utf-8"))
size = {}
for line in open(catp, encoding="utf-8"):
    a, b = line.rstrip("\n").split("\t")
    size["state/catalogue/" + a] = int(b)
out, files = [], {}
rows = [(lg, pid, cn, reason, m) for lg, pid, cn, n, reason in groups for m in want[lg, pid]] + [("日天皇杯", "299", "德岛", "（不在清单的「拒」里；日乙那组撞车的那一场）", tok)]
for lg, pid, cn, reason, m in rows:
    y = int(m[5][:4])
    cands = [s for s in scopes if s["code"] == CODE[lg] and s["season"] in (y - 1, y, y + 1)]
    cands.sort(key=lambda s: (abs(s["season"] - y), s["run"]))
    out.append(dict(league=lg, pid=pid, canonical=cn, reason=reason, match_id=m[0], kickoff_utc=m[5], home=T[m[3]], away=T[m[4]], status=m[7], candidates=[(s["season"], s["path"], s["sha256"]) for s in cands]))
    for s in cands:
        if s["season"] == y:
            files[s["path"]] = size.get(s["path"])
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for x in out:
    print(x["league"], x["pid"], x["canonical"], x["match_id"], x["kickoff_utc"][:16], x["home"], "-", x["away"], x["status"], "候选", len(x["candidates"]))
print("同年份的候选文件", len(files), "个，合计字节", sum(v or 0 for v in files.values()), "；查不到大小的", sum(1 for v in files.values() if v is None))
