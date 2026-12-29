"""猜的总进球、两队差，散得合不合适：真的对猜的做一条直线，斜率 1 才合适，小于 1＝猜得太散。用法：slope.py <b1.jsonl> …"""
import collections, json, sys
import numpy as np
rows = [r for p in sys.argv[1:] for r in map(json.loads, open(p, encoding="utf-8")) if "id" in r]
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}; rng = np.random.default_rng(0)
def fit(x, y, group):
    # 每个赛事自己的平均先减掉：只看同一个赛事里头谁高谁低
    x, y = x.astype(float).copy(), y.astype(float).copy()
    for g in np.unique(group): k = group == g; x[k] -= x[k].mean(); y[k] -= y[k].mean()
    s = (x @ y) / (x @ x); e = y - s * x; return s, np.sqrt((x * x) @ (e * e)) / (x @ x), x.std()
def show(title, part):
    if len(part) < 150: return
    g = np.array([r["goals"] for r in part], float); names = np.array([r["league"] for r in part]); same = np.zeros(len(part), int); out = f"{title:<8} {len(part):>6} 场"
    for key in ("现在", "只看进球", "只看挣来"):
        m = np.array([r["m"][key][:2] for r in part]); t, d = m.sum(1), m[:, 0] - m[:, 1]
        a, b, c = fit(t, g.sum(1), same), fit(t, g.sum(1), names), fit(d, g[:, 0] - g[:, 1], same)
        out += f" ｜{key} 总数 {a[0]:.2f}±{a[1]:.2f}（同赛事里 {b[0]:.2f}±{b[1]:.2f}，散 {b[2]:.2f}） 差 {c[0]:.2f}±{c[1]:.2f}（散 {c[2]:.2f}）"
    print(out)
show("全部", rows)
for k in ("league", "cup", "uefa", "national", "other"): show(k, [r for r in rows if r["kind"] == k])
show("五大", [r for r in rows if r["league"] in BIG])
C = collections.Counter(r["league"] for r in rows)
for l, n in C.most_common(14): show(l, [r for r in rows if r["league"] == l])
