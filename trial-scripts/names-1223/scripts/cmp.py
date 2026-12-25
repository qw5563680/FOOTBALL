"""把核对窗口试合并结果表里的队名，和我的两份底稿（45＋3）逐个对。用法：cmp.py <评论.md> <draft45.json> <draft3.json>"""
import json, re, sys
body = open(sys.argv[1], encoding="utf-8").read()
body = body[body.index("## ① "):body.index("没并成的 1 支")]
mine = {}
for p in sys.argv[2:4]:
    for league, rows in json.load(open(p, encoding="utf-8")).items():
        for pid, e in rows.items():
            mine.setdefault(league, {})[e["canonical"]] = pid
theirs = {}
for line in body.splitlines():
    m = re.match(r"\| (\S+) \| (\d+) \| (.+) \|$", line)
    if not m or m.group(1) == "赛事":
        continue
    league, n, cell = m.group(1), int(m.group(2)), m.group(3)
    names = {}
    for part in re.split(r"、(?![^（]*）)", cell):
        mm = re.match(r"(.+?) (\d+)(?:（另 (.+?)）)?$", part.strip())
        names[mm.group(1)] = (int(mm.group(2)), mm.group(3))
    assert len(names) == n, (league, n, names)
    theirs[league] = names
tot = 0; both = 0
for league in sorted(set(mine) | set(theirs)):
    a, b = set(mine.get(league, {})), set(theirs.get(league, {}))
    print(league, "我", len(a), "它", len(b), "只我有", sorted(a - b), "只它有", sorted(b - a))
    tot += sum(v[0] for v in theirs.get(league, {}).values())
print("我的条目", sum(len(v) for v in mine.values()), "它表里的队", sum(len(v) for v in theirs.values()), "它表里本赛事场数相加", tot)
extra = [(lg, nm, v[1]) for lg, d in theirs.items() for nm, v in d.items() if v[1]]
print("带「另」的", len(extra)); s = 0
for lg, nm, x in extra:
    for seg in x.split("、"):
        s += int(seg.split()[-1])
    print("  ", lg, nm, x)
print("「另」相加", s, "；本赛事＋另", tot + s)
