"""calib.py <outer.pkl> <table.npz> [细]：国家队的比赛，看好的那一边报多少、真赢多少；还有「谁强谁弱分得开不开」（赢球那一边得的机会）。"""
import pickle, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); T = np.load(sys.argv[2]); idx = np.array(Z["idx"]); R = Z["res"]; n = min(len(v) for k, v in R.items() if isinstance(k, tuple)); idx = idx[:n]
nat = np.array(R["national"])[:n]; t = T["truth"].reshape(-1, 2)[idx]; gap = t[:, 0] - t[:, 1]
for name in ("里面", "乙", "甲"):
    for w in sorted({k[1] for k in R if isinstance(k, tuple) and k[0] == name}):
        v = np.array(R[name, w, "不拉"][:n], float); h, d, a = v[:, 3], v[:, 4], v[:, 5]; home = h >= a; fav = np.where(home, h, a); won = np.where(home, gap > 0, gap < 0); m = nat
        o = []
        for lo, hi in ((0, .45), (.45, .55), (.55, .65), (.65, .75), (.75, 1.01)):
            q = m & (fav >= lo) & (fav < hi); o.append(f"{lo:.2f}+ {q.sum()}场 报{100*fav[q].mean():.1f} 真{100*won[q].mean():.1f}")
        und = np.where(home, a, h); uw = np.where(home, gap < 0, gap > 0)
        print(name, w, "看好的一边 报%.1f 真%.1f | 平 报%.1f 真%.1f | 另一边 报%.1f 真%.1f" % (100*fav[m].mean(), 100*won[m].mean(), 100*d[m].mean(), 100*(gap[m]==0).mean(), 100*und[m].mean(), 100*uw[m].mean()), "|", "；".join(o))
