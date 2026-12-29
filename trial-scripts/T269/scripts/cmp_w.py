"""对数：try_w.py（真开关）出的一周，和草稿量数（try_d.py、try_f.py 的出口）逐场比。用法：cmp_w.py <w 的出口> <d 的出口> <f 的出口> [主干＋T268 没装开关那棵出的]"""
import json, sys
def read(p): return {r["id"]: r for r in map(json.loads, open(p, encoding="utf-8"))}
w, d, f = read(sys.argv[1]), read(sys.argv[2]), read(sys.argv[3])
ids = sorted(w); assert set(ids) <= set(d) and set(ids) <= set(f)
print("这一周", len(ids), "场")
def gap(a, ka, b, kb):
    worst = 0.0
    for i in ids:
        worst = max(worst, *(abs(x - y) for x, y in zip(a[i]["p"][ka], b[i]["p"][kb])), abs(a[i]["s"][ka] - b[i]["s"][kb]), abs(a[i]["t"][ka] - b[i]["t"][kb]))
    return worst
for kw, src, name, ks in (("底", d, "d 那趟", "底"), ("b", d, "d 那趟", "b"), ("b全", d, "d 那趟", "b全"), ("d", d, "d 那趟", "d"), ("d全", d, "d 那趟", "d全"), ("a", f, "f 那趟", "a"), ("a全", f, "f 那趟", "a全"), ("e", f, "f 那趟", "e"), ("e全", f, "f 那趟", "e全")):
    print(f"  真开关的 {kw} 对 {name}的 {ks}：三样概率、比分损失、总进球损失，逐场最多差 {gap(w, kw, src, ks):.2e}")
if len(sys.argv) > 4:
    m = read(sys.argv[4]); assert set(m) == set(ids)
    for k in ("底", "a", "b", "a全", "b全"): print(f"  装了开关的 {k} 对没装开关那棵的 {k}：逐场最多差 {gap(w, k, m, k):.2e}")
n = len(ids)
for k in ("a", "e", "b", "d", "a全", "e全", "b全", "d全"):
    print(f"  {k}：平均主胜 {100 * sum(w[i]['p'][k][0] for i in ids) / n:.1f}，比分损失 {sum(w[i]['s'][k] for i in ids) / n:.4f}，总进球损失 {sum(w[i]['t'][k] for i in ids) / n:.4f}")
print("  真的主胜 %.1f" % (100 * sum(w[i]["real"] == "h" for i in ids) / n))
