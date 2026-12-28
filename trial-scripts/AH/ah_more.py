"""接在 ah_count.py 后面跑：① 结算函数对一遍手算；② 早一点那时押的，收盘时盘口往哪边走；③ 我们和盘口，谁估「赢盘」估得准。"""
import math, sys
src = open(sys.argv[1], encoding="utf-8").read().split('for title, line, h, a in (')[0]
sys.argv = [sys.argv[1], *sys.argv[2:]]
exec(compile(src, "ah_count.py", "exec"))
checks = [(1, -1, 2, 1), (1, -.75, 2, 1.5), (0, -.25, 2, .5), (0, .25, 2, 1.5), (2, -1.5, 1.9, 1.9), (1, -1.5, 1.9, 0), (-1, .75, 2, .5), (-1, 1, 2, 1), (-1, 1.25, 2, 1.5), (0, 0, 2, 1)]
print("手算对上", all(abs(back(m, l, p) - v) < 1e-9 for m, l, p, v in checks))
num = lambda r, *k: [float(r[x]) if r.get(x) else None for x in k]
move, val = collections.Counter(), []
for r in rows:
    l0, h0, a0, l1, h1, a1 = num(r, "AHh", "AvgAHH", "AvgAHA", "AHCh", "AvgCAHH", "AvgCAHA")
    if None in (l0, h0, a0, l1, h1, a1): continue
    e, side = max((expect(r["g"]["grid"], "h", l0, h0), "h"), (expect(r["g"]["grid"], "a", l0, a0), "a"))
    if e < 1.05: continue
    s = 1 if side == "h" else -1
    if l1 != l0: toward = (l0 - l1) * s > 0  # 主队让得更多＝盘口往主队走
    else:
        p0, p1 = (1 / h0) / (1 / h0 + 1 / a0), (1 / h1) / (1 / h1 + 1 / a1); d = (p1 - p0) * s
        if abs(d) < .005: move["没怎么动"] += 1; continue
        toward = d > 0
    move["往我们这边走" if toward else "往对面走"] += 1
print("早一点的平均价，自己算收回 ≥ 105 的：收盘时盘口", dict(move))
ll = [0.0, 0.0, 0.0]; n = 0
for r in rows:
    l1, h1, a1 = num(r, "AHCh", "AvgCAHH", "AvgCAHA")
    if None in (l1, h1, a1) or round(l1 * 2) % 2 == 0 or abs(l1 * 2 - round(l1 * 2)) > 1e-9: continue  # 只看半球盘，没有退本
    y = r["g"]["h"] - r["g"]["a"] + l1 > 0; ours = expect(r["g"]["grid"], "h", l1, 1.0); price = (1 / h1) / (1 / h1 + 1 / a1); n += 1
    for i, p in enumerate((ours, price, .5)): ll[i] -= math.log(p if y else 1 - p)
print(f"半球盘 {n} 场，估主队赢盘的对数损失（小的好）：我们 {ll[0] / n:.4f}，盘口 {ll[1] / n:.4f}，闭着眼对半 {ll[2] / n:.4f}")
