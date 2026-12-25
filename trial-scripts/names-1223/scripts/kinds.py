"""别名表里证据的种类各几条；底稿里南锡和 5 支英锦标赛队的条目长什么样。用法：kinds.py <api_football.json> <draft45.json>"""
import collections, json, sys
al = json.load(open(sys.argv[1], encoding="utf-8"))
c = collections.Counter(); st = collections.Counter(); ex = {}
for lg, rows in al.items():
    if not isinstance(rows, dict):
        continue
    for pid, e in rows.items():
        if not isinstance(e, dict):
            continue
        st[e.get("status")] += 1
        ev = e.get("evidence")
        kinds = tuple(sorted({x.get("kind") for x in ev if isinstance(x, dict)})) if isinstance(ev, list) else (type(ev).__name__,)
        c[kinds] += 1; ex.setdefault(kinds, (lg, pid, e.get("canonical")))
print("状态", dict(st))
for k, n in c.most_common():
    print(n, k, "例", ex[k])
d = json.load(open(sys.argv[2], encoding="utf-8"))
e = d["法国杯"]["102"]
print("南锡条目的键", sorted(e)); print(json.dumps(e, ensure_ascii=False)[:1500])
for pid, e in d["英锦标赛"].items():
    if e["canonical"] in ("谢周三", "米尔顿", "奥德汉姆", "诺茨郡", "布莱克浦"):
        print(pid, e["canonical"], e["binding_scope"], "证据", len(e["evidence"]), "条；见证", len(e["evidence"][0].get("witnesses", e["evidence"][0].get("fixtures", []))))
