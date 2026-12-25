"""只读：数对照表里每种状态、每种证据、每个赛事各多少条。用法 alias_kinds.py <api_football.json>"""
import collections, json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
st = collections.Counter(); by = collections.defaultdict(collections.Counter); kinds = collections.defaultdict(collections.Counter); keys = collections.defaultdict(collections.Counter)
for league, entries in d.items():
    if not isinstance(entries, dict):
        continue
    for pid, e in entries.items():
        if not isinstance(e, dict):
            st["非字典"] += 1; continue
        s = e.get("status", "无"); st[s] += 1; by[s][league] += 1
        for k in e: keys[s][k] += 1
        ev = e.get("evidence")
        if isinstance(ev, list):
            for x in ev[:1]:
                kinds[s][x.get("kind", "无kind") if isinstance(x, dict) else type(x).__name__] += 1
        elif isinstance(ev, dict):
            kinds[s]["dict:" + str(ev.get("kind", "无kind"))] += 1
        else:
            kinds[s]["无证据"] += 1
print("状态", dict(st))
for s in st:
    print("==", s); print(" 赛事", dict(by[s].most_common(40))); print(" 第一条证据的 kind", dict(kinds[s].most_common(12))); print(" 字段", dict(keys[s].most_common(16)))
