import sys
import numpy as np
r = np.load(sys.argv[1])["rows"]; kind, side, own, other, y = r[:, :5].T.astype(int); p, q = r[:, 5:8], r[:, 8:11]
i = np.arange(len(r)); lp, lq = -np.log(p[i, y]), -np.log(q[i, y]); move = np.abs(p - q).max(1) * 100
rng = np.random.default_rng(1); match = i // 2
def show(name, mask):
    if mask.sum() < 30: print(name, int(mask.sum()), "太少"); return
    d = (lq - lp)[mask] * 100; m = match[mask]; ids, inv = np.unique(m, return_inverse=True); s = np.bincount(inv, d); c = np.bincount(inv)
    boots = [s[k].sum() / c[k].sum() for k in (rng.integers(0, len(ids), len(ids)) for _ in range(2000))]
    print(f"{name}：{int(mask.sum())} 次（{len(ids)} 场）；认得比不认得每百场少扣 {d.mean():.2f}（{np.quantile(boots, .025):.2f} 到 {np.quantile(boots, .975):.2f}）；扣分 {lq[mask].mean():.4f} → {lp[mask].mean():.4f}；首选中 {(q[mask].argmax(1) == y[mask]).mean() * 100:.1f}% → {(p[mask].argmax(1) == y[mask]).mean() * 100:.1f}%；平均动 {move[mask].mean():.1f} 个点")
show("全部", kind >= 0)
for k, name in enumerate(("欧战", "国内杯赛", "国家队", "别的")): show(name, kind == k)
for lo, hi in ((5, 30), (30, 100), (100, 300), (300, 10 ** 6)): show(f"欧战，这支队已知 {lo} 到 {hi} 场", (kind == 0) & (own >= lo) & (own < hi))
for lo, hi in ((5, 30), (30, 100), (100, 10 ** 6)): show(f"不算国家队，已知 {lo} 到 {hi} 场", (kind != 2) & (own >= lo) & (own < hi))
