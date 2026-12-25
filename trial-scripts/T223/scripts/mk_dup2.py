import re, sys
d = sys.argv[1]
s = open(d + "/dup_people.py", encoding="utf-8").read()
def rep(a, b):
    global s
    assert s.count(a) == 1, a[:40]
    s = s.replace(a, b)
rep('L = collections.Counter();', 'NM = collections.Counter(); PN = collections.Counter(); L = collections.Counter();')
rep('            a, b = v[0][2], v[1][2]\n', '            a, b = v[0][2], v[1][2]\n            NM[(kind, "名字不同" if a.get("name") != b.get("name") else "名字相同、号码不同" if a.get("number") != b.get("number") else "名字号码都相同")] += 1\n')
rep('occ[pid].append((t["team"]["id"], (p.get("statistics") or [{}])[0]))', 'occ[pid].append((t["team"]["id"], (p.get("statistics") or [{}])[0], (p.get("player") or {}).get("name")))')
rep('            P[kind] += 1\n', '            P[kind] += 1\n            PN[(kind, "名字不同" if len({x[2] for x in v}) > 1 else "名字相同")] += 1\n')
rep('print("ok")', 'print("首发 名字", sorted(NM.items(), key=lambda x: -x[1])); print("球员 名字", sorted(PN.items(), key=lambda x: -x[1])); print("ok")')
open(d + "/dup_people2.py", "w", encoding="utf-8").write(s); print("written")
