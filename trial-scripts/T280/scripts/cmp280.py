"""cmp280.py <outer.pkl> <table.npz> <底：候选,队宽,拉法> <比：候选,队宽,拉法> …：每 100 场差多少（负＝更准），按星期整块重抽 95% 范围。"""
import pickle, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); T = np.load(sys.argv[2]); idx = np.array(Z["idx"]); R = Z["res"]; nat = np.array(R["national"]); comp = T["competition"].astype(str)[idx]; wk = T["day"].astype("datetime64[D]").astype(int)[idx] // 7
def cell(s): a, w, h = s.split(","); return np.array(R[a, float(w), h], float)
def line(a, b, m):
    rng = np.random.default_rng(7); o = []
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); u, i = np.unique(wk[m], return_inverse=True); s, c = np.bincount(i, d), np.bincount(i); r = rng.integers(0, len(u), (2000, len(u))); q = s[r].sum(1) / c[r].sum(1); o.append(f"{d.mean():+.2f} ({np.quantile(q, .025):+.2f}, {np.quantile(q, .975):+.2f})")
    return f"胜平负 {o[0]} | 比分 {o[1]} | 首选 {int(b[m, 2].sum())}→{int(a[m, 2].sum())}"
base = cell(sys.argv[3]); G = {"国家队": nat, "不是国家队的": ~nat}
if "细" in sys.argv: G.update({c: comp == c for c in sorted(set(comp[nat]), key=lambda c: -(comp == c).sum()) if (comp == c).sum() >= 40})
print("底：", sys.argv[3], {g: (int(m.sum()), np.round(base[m, :2].mean(0), 4).tolist(), int(base[m, 2].sum())) for g, m in list(G.items())[:2]})
for s in sys.argv[4:]:
    if s == "细": continue
    a = cell(s); print("==", s)
    for g, m in G.items(): print("  ", g, int(m.sum()), line(a, base, m))
