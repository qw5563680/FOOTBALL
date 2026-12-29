"""比两份 edges.py 的输出。用法：diff.py <改前.json> <改后.json>"""
import collections, json, sys
a, b = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
for part in ("edges", "today"):
    x, y = a[part], b[part]; assert x.keys() == y.keys(); print("==", part, len(x))
    for i, name in ((0, "欧战"), (1, "杯赛"), (2, "下一场")):
        moved = {k: (x[k][i], y[k][i]) for k in x if x[k][i] != y[k][i]}
        if i < 2: print(name, "变了", len(moved), collections.Counter(moved.values()).most_common())
        else: print(name, "变了", len(moved), collections.Counter((p is not None, q is not None) for p, q in moved.values()))
        print("   赛事", collections.Counter(x[k][3] for k in moved).most_common(12)); print("   年份", sorted(collections.Counter(x[k][4][:4] for k in moved).items()))
        for k in list(moved)[:4]: print("     ", k, x[k][3:], moved[k])
