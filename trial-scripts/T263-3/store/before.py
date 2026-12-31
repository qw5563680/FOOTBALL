"""before.py <存档 state> <名字文件夹>：11-15 起踢的比赛，开球以前就看到名字的有多少。"""
import collections as C, csv, glob, json, sys
from datetime import datetime, timedelta
S, F = sys.argv[1:3]; first = {}
for f in glob.glob(F + "/apif_referees_*.csv"):
    for r in csv.DictReader(open(f, encoding="utf-8", newline="")):
        k = f"apif:{r['provider_match_id']}"; first[k] = min(first.get(k, "9"), r["captured_utc"])
T = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
rows, ids = {}, C.defaultdict(set)
for l in open(S + "/matches.jsonl", encoding="utf-8"):
    r = json.loads(l); rows[r[0]] = r; ids[r[0]].add(r[0])
    if r[10]: ids[r[0]].add(r[10]); ids[r[10]].add(r[0])
for l in open(S + "/match_rounds.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r[1] == "apif": ids[r[0]].add(r[2])
done = {json.loads(l)[0] for l in open(S + "/results.jsonl", encoding="utf-8")}
tot = C.defaultdict(lambda: [0, 0, 0]); seen = set()
for k in done:
    r = rows[k]
    if not "2026-11-15" <= r[5] < "2026-12-31": continue
    a = sorted(i for i in ids[k] if i.startswith("apif:"))
    if not a or a[0] in seen: continue
    seen.add(a[0]); t = [first[i] for i in a if i in first]; v = tot[r[2]]; v[0] += 1; v[1] += bool(t); v[2] += bool(t) and T(min(t)) < T(r[5])
s = [sum(v[i] for v in tot.values()) for i in range(3)]; print("11-15 到 12-30 踢完", s[0], "场，有名字", s[1], "，开球以前就有", s[2])
print("；".join(f"{k} {v[2]}/{v[0]}" for k, v in sorted(tot.items(), key=lambda t: -t[1][2]) if v[0] >= 10))
