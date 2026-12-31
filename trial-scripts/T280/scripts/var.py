"""var.py <var_y.pkl> <table.npz>：试过没要的几种写法，和同一份里「一样宽」比。"""
import pickle, sys
import numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); T = np.load(sys.argv[2]); idx = np.array(Z["idx"]); R = Z["res"]; nat = np.array(R["national"]); wk = T["day"].astype("datetime64[D]").astype(int)[idx] // 7
print(sorted({k for k in R if k != "national"}, key=str))
def cells(a, b, m):
    rng = np.random.default_rng(7); u, i = np.unique(wk[m], return_inverse=True); pick = rng.integers(0, len(u), (2000, len(u))); o = []
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); s, c = np.bincount(i, d), np.bincount(i); q = s[pick].sum(1) / c[pick].sum(1); o.append(f"{d.mean():+.2f}（{np.quantile(q,.025):+.2f} 到 {np.quantile(q,.975):+.2f}）")
    return "｜".join(o) + f" 首选 {int(b[m,2].sum())}→{int(a[m,2].sum())}"
ws = sorted({k[1] for k in R if k != "national"})
print("宽", ws, "国家队", nat.sum(), "别的", (~nat).sum())
for name in ("乙", "乙分", "甲", "甲分", "甲加"):
    base = np.array(R["乙" if name.startswith("乙") else "甲", ws[0], "不拉"], float)
    for w in ws:
        for how in ("不拉", "不拉自己rho"):
            if (name, w, how) not in R: continue
            a = np.array(R[name, w, how], float); print(name, w, how, "国家队", cells(a, base, nat), "| 别的", cells(a, base, ~nat))
