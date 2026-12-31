"""两份走出来的数合起来比：只有库里的国家队比赛、宽 0.3 当底；和「加了二十个国家队赛事」的各个宽度比（考的是同一批比赛）。
用法：cross280.py <底.pkl> <比.pkl> <table.npz> <候选,…> <宽,…>"""
import pickle, sys, numpy as np
A, B = (pickle.load(open(p, "rb")) for p in sys.argv[1:3]); T = np.load(sys.argv[3])
assert A["idx"] == B["idx"]; idx = np.array(A["idx"]); nat = np.array(A["res"]["national"]); assert (nat == np.array(B["res"]["national"])).all()
wk = T["day"].astype("datetime64[D]").astype(int)[idx] // 7
def line(a, b, m):
    rng = np.random.default_rng(7); o = []
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); u, i = np.unique(wk[m], return_inverse=True); s, c = np.bincount(i, d), np.bincount(i); r = rng.integers(0, len(u), (2000, len(u))); q = s[r].sum(1) / c[r].sum(1); o.append(f"{d.mean():+.2f} ({np.quantile(q, .025):+.2f}, {np.quantile(q, .975):+.2f})")
    return f"胜平负 {o[0]} | 比分 {o[1]} | 首选 {int(b[m, 2].sum())}→{int(a[m, 2].sum())}"
for c in sys.argv[4].split(","):
    base = np.array(A["res"][c, 0.3, "不拉"], float)
    for w in map(float, sys.argv[5].split(",")):
        for tag, Z in (("库里的", A), ("加二十个", B)):
            a = np.array(Z["res"][c, w, "不拉"], float); print(c, w, tag, "国家队", int(nat.sum()), line(a, base, nat), "‖ 别的", int((~nat).sum()), line(a, base, ~nat))
