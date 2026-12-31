"""cmp279.py <real279.pkl> <table.npz>：每 100 场损失差多少（负＝学了更准），按星期整块重抽 95% 范围；国家队的比赛、和踢过这些俱乐部赛事的球队的比赛分开看。"""
import pickle, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); info = Z["info"]; I = Z["inner"]; T = np.load(sys.argv[2])
nat = np.array([i[2] for i in info]); kind = np.array([i[3] for i in info]); near = np.array([i[4] for i in info]); wk = np.array([i[5] for i in info]); key = {i[0]: n for n, i in enumerate(info)}
def line(a, b, m, w):
    rng = np.random.default_rng(3301); o = []; u, inv = np.unique(w[m], return_inverse=True); pick = rng.integers(0, len(u), (2000, len(u)))
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); s, c = np.bincount(inv, d), np.bincount(inv); q = s[pick].sum(1) / c[pick].sum(1); o.append(f"{d.mean():+.2f} ({np.quantile(q, .025):+.2f}, {np.quantile(q, .975):+.2f})")
    top = 100 * np.abs(a[m, 3:6] - b[m, 3:6]).max(1)
    return f"胜平负 {o[0]} | 比分 {o[1]} | 首选 {int(b[m, 2].sum())}→{int(a[m, 2].sum())} | 每场动 平均 {top.mean():.2f}、最多 {top.max():.1f} 点"
def groups(ix):
    n, k, t = nat[ix], kind[ix], near[ix]
    return {"国家队": n, "踢过这些赛事的俱乐部的比赛": ~n & (t > 0), "  联赛": ~n & (t > 0) & (k == "league"), "  国内杯赛": ~n & (t > 0) & (k == "cup"), "  别的": ~n & (t > 0) & ~np.isin(k, ["league", "cup"]), "别的俱乐部": ~n & (t == 0)}
pairs = [("都学", "都不学"), ("不学俱乐部", "都不学"), ("不学国家队", "都不学")]; label = {"都学": "两样都学", "不学俱乐部": "只学国家队的", "不学国家队": "只学俱乐部的"}
every = np.arange(len(info))
for a, b in pairs:
    print("== 里面那一层：", label[a], "比都不学")
    for g, m in groups(every).items():
        if m.sum(): print("  ", g, int(m.sum()), line(I[a], I[b], m, wk))
ids = T["match"].astype(str); ix = np.array([key[ids[i]] for i in Z["order"]])
for which in ("乙", "甲"):
    for a, b in pairs:
        print("== 最后出来的（候选", which + "）：", label[a], "比都不学" + ("；联赛那一半两个候选用同一种学法" if which == "甲" else ""))
        for g, m in groups(ix).items():
            if m.sum(): print("  ", g, int(m.sum()), line(Z["outer"][which, a], Z["outer"][which, b], m, wk[ix]))
