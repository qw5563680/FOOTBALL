"""两批里的球队，库里本季已经有的（已经在每周问的名单里）有几支。用法：python3 -I newteams.py batch_season.json teams.json matches.jsonl teams.jsonl index.jsonl"""
import json, sys, re
b = json.load(open(sys.argv[1], encoding="utf-8")); T = json.load(open(sys.argv[2], encoding="utf-8")); new = {r["code"] for r in b}
inn = {t for t, v in T.items() if any(x["league_id"] in new for x in v)}
have = set()
for l in open(sys.argv[5], encoding="utf-8"):
    r = json.loads(l)
    if r[7] >= "2026-01-01": have |= {str(r[8]), str(r[9])}
rows = {}
for l in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(l); rows[str(r[0])] = r
def ids(r):
    out = set(re.findall(r"^apif:team:(\d+)$", r[1]))
    for a in json.loads(r[2]) if isinstance(r[2], str) else r[2]: out |= set(re.findall(r"apif:[^:]*:?team:(\d+)$", a))
    return out
for l in open(sys.argv[3], encoding="utf-8"):
    r = json.loads(l)
    if r[5] >= "2026-01-01" and r[1] == "apif":
        for t in (r[3], r[4]): have |= ids(rows[str(t)])
print("两批球队", len(inn), "；库里 2026 年以来已经有的", len(inn & have), "；新的", len(inn - have), "；现在库里 2026 年以来的接口编号", len(have))
