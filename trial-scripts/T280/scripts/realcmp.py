"""realcmp.py <real.pkl>：真程序里面那一层，各宽度比「和俱乐部一样宽」准多少；强队报低了多少。"""
import pickle, sys
from collections import Counter
import numpy as np
info, R, L = pickle.load(open(sys.argv[1], "rb")); nat = np.array([i[2] for i in info]); kind = np.array([i[3] for i in info]); comp = np.array([i[1] for i in info]); wk = np.array([i[5] for i in info]); ws = sorted(R)
def line(a, b, m):
    o = []; rng = np.random.default_rng(3301); u, inv = np.unique(wk[m], return_inverse=True); pick = rng.integers(0, len(u), (2000, len(u)))
    for j in (0, 1):
        d = 100 * (a[m, j] - b[m, j]); s, c = np.bincount(inv, d), np.bincount(inv); q = s[pick].sum(1) / c[pick].sum(1); o.append(f"{d.mean():+.2f} ({np.quantile(q, .025):+.2f}, {np.quantile(q, .975):+.2f})")
    return f"胜平负 {o[0]} | 比分 {o[1]} | 首选 {int(b[m, 2].sum())}→{int(a[m, 2].sum())}"
women = np.isin(comp, ["奥运女足", "女亚洲杯", "女东亚锦", "亚运女足"])
G = {"国家队（成年、青年、女子都算）": nat, "  成年男子": nat & (kind == "national"), "  青年": nat & (kind != "national") & ~women, "  女子": women & nat, "别的全部": ~nat, "  联赛": kind == "league", "  国内杯赛": kind == "cup", "  欧战": kind == "uefa", "全部": np.ones(len(nat), bool)}
if "细" in sys.argv: G = {c: comp == c for c, n in Counter(comp[nat]).most_common() if n >= 20}
for g, m in G.items():
    print(f"{g} {m.sum()} 场，和俱乐部一样宽时每场损失 {R[ws[0]][m, 0].mean():.4f} | {R[ws[0]][m, 1].mean():.4f}")
    for w in ws[1:]: print(f"    宽 {w}：{line(R[w], R[ws[0]], m)}")
if "细" not in sys.argv:
    print("国家队的比赛，看好的那一边（主胜、客胜里大的）照「一样宽」时报多少分档：每档 场数、报、真赢了")
    base = R[ws[0]]; fav = np.maximum(base[:, 3], base[:, 5]); home = base[:, 3] >= base[:, 5]; won = np.where(home, base[:, 6] > 0, base[:, 6] < 0)
    for lo, hi in ((0, .45), (.45, .55), (.55, .65), (.65, .75), (.75, .85), (.85, 1.01), (0, 1.01)):
        m = nat & (fav >= lo) & (fav < hi)
        if m.sum(): print(f"  {lo:.2f}–{hi:.2f}：{m.sum()} 场，报 {100*fav[m].mean():.1f}，真 {100*won[m].mean():.1f}；" + "；".join(f"宽 {w} 报 {100*np.where(home, R[w][:, 3], R[w][:, 5])[m].mean():.1f}" for w in ws[1:]))
    for name, m in (("国家队", nat), ("别的", ~nat)): print(name, "每场最多动（主胜、平、客胜，点）", {w: round(100 * np.abs(R[w][m, 3:6] - base[m, 3:6]).max(), 2) for w in ws[1:]}, "平均", {w: round(100 * np.abs(R[w][m, 3:6] - base[m, 3:6]).max(1).mean(), 3) for w in ws[1:]})
