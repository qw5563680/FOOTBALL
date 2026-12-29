"""比 try_t264.py 的两种样子：每场胜平负最多差几个点、平均差、换首选几场、进球差。用法：cmp_effect.py <effect.jsonl> <改前> <改后> [前几场]"""
import json, sys
rows = {}
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line); rows[r["shape"].split("=")[0]] = r
a, b = rows[sys.argv[2]], rows[sys.argv[3]]; top = int(sys.argv[4]) if len(sys.argv) > 4 else 3
assert a["ids"] == b["ids"]; print(f"{sys.argv[2]} → {sys.argv[3]}：{len(a['ids'])} 场")
for key in ("base", "t164-a", "t164-b"):
    d = [max(abs(x - y) for x, y in zip(p[:3], q[:3])) for p, q in zip(a[key], b[key])]
    g = [max(abs(x - y) for x, y in zip(p[3:], q[3:])) for p, q in zip(a[key], b[key])]
    flips = sum(max(range(3), key=p.__getitem__) != max(range(3), key=q.__getitem__) for p, q in zip(a[key], b[key]))
    order = sorted(range(len(d)), key=lambda i: -d[i])[:top]
    print(f"  {key}: 最多 {100 * max(d):.3f} 点，平均 {100 * sum(d) / len(d):.4f}，过 0.1 点 {sum(x > .001 for x in d)} 场，换首选 {flips}，进球最多差 {max(g):.4f}；" + "；".join(f"{b['names'][i]} {100 * d[i]:.3f}" for i in order))
print("  中立/客队主场", sum(f[0] for f in b["flags"]), sum(f[1] for f in b["flags"]))
