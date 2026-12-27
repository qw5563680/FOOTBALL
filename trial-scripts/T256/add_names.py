"""试算用：把认出来的编号写进对照表（只在草稿目录里）。用法：python3 -I add_names.py <对照表> <proved.json>"""
import json, sys
from collections import Counter
path, proved = sys.argv[1:3]
al = json.load(open(path, encoding="utf-8")); before = sum(len(v) for v in al.values() if isinstance(v, dict))
usable = {int(p) for es in al.values() if isinstance(es, dict) for p, e in es.items() if isinstance(e, dict) and e.get("status") in ("approved", "auto_verified") and "binding_scope" not in e}
added = Counter()
for key, (label, name, games) in json.load(open(proved, encoding="utf-8")).items():
    lg, pid = key.split(":")
    if int(pid) in usable: continue
    al.setdefault(lg, {})[pid] = dict(name=label, canonical=name, status="approved", binding_scope=dict(leagues=[lg], category="club/men/senior/first"),
        evidence=[dict(kind="trial")], approved_by="qw5563680", approved_utc="2026-12-27T20:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1"); added[lg] += 1
open(path, "w", encoding="utf-8").write(json.dumps(al, ensure_ascii=False, indent=2) + "\n"); print("原有", before, "加", dict(added), sum(added.values()))
