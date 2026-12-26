"""欧罗巴、欧协联里「没记号、没条目」的绑定，杯赛联合那条路的审计（apif_cup_aliases.csv）里各是什么状态。
用法 union_cov.py <teams.jsonl> <api_football.json> <apif_cup_aliases.csv>"""
import csv, json, re, sys
from collections import Counter
table = json.load(open(sys.argv[2], encoding="utf-8"))
aud = {(r["league"], r["team_id"]): r for r in csv.DictReader(open(sys.argv[3], encoding="utf-8", newline=""))}
pat = re.compile(r"^apif:(欧罗巴|欧协联):team:(\d+)$")
out = Counter(); bad = []
for line in open(sys.argv[1], encoding="utf-8"):
    tid, name, aliases = json.loads(line)
    if name.startswith(("apif:", "fdorg:", "fd:")): continue
    labels = json.loads(aliases)
    for lab in labels:
        m = pat.match(lab)
        if not m or "t209:" + lab in labels or m.group(2) in table.get(m.group(1), {}): continue
        st = aud.get(m.groups(), {}).get("status", "审计里没有")
        out[(m.group(1), st)] += 1
        if st != "auto_verified": bad.append((m.group(1), m.group(2), name, st, aud.get(m.groups(), {}).get("reason", "")))
print(dict(out)); print("没认的", len(bad)); [print("  ", b) for b in bad[:12]]
