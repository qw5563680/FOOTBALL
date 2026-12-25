"""用法：score.py <结果 pkl> [逐赛事]。同场对数损失差（做法 − 现在），UTC 周整块重抽样 2,000 次，种子 3301，95% 区间；负数 = 更准。"""
import collections, math, pickle, sys
import numpy as np, pandas as pd
DAY = 86400 * 10**9; TIERS = {"英冠": "英超", "英甲": "英冠", "德乙": "德甲", "德丙": "德乙", "法乙": "法甲", "荷乙": "荷甲", "葡甲": "葡超", "日乙": "日职", "韩职K2": "韩职", "挪甲": "挪超", "瑞典超甲": "瑞超"}
LOWER = {high: low for low, high in TIERS.items()}
prob, info = collections.defaultdict(dict), {}
for name, _, rows, *_x in pickle.load(open(sys.argv[1], "rb")):
    for m, l, k, h, a, hg, ag, ph, pd_, pa, eh, ea, c, t, f in rows:
        prob[name][m] = (ph, pd_, pa, c, t, f); info[m] = (l, k, h, a, hg, ag)
names = [n for n in prob]; ms = sorted((m for m in info if all(m in prob[n] for n in names)), key=lambda m: info[m][1])
def losses(n):
    out = []
    for m in ms:
        ph, d, pa, c, t, f = prob[n][m]; hg, ag = info[m][4:]
        out.append([-math.log(max(x, 1e-9)) if x is not None else np.nan for x in (ph if hg > ag else d if hg == ag else pa, c, t, f)])
    return np.array(out)
X = {n: losses(n) for n in names}; L = np.array([info[m][0] for m in ms]); K = np.array([info[m][1].value for m in ms]); W = (K - 4 * DAY) // (7 * DAY)
def boot(d, w):
    u, inv = np.unique(w, return_inverse=True); s, c = np.bincount(inv, weights=d), np.bincount(inv); i = np.random.default_rng(3301).integers(0, len(u), (2000, len(u))); return np.percentile(s[i].sum(1) / c[i].sum(1), [2.5, 97.5])
def show(title, mask, marks=(0, 1, 2, 3)):
    if mask.sum() < 40: return
    for n in names:
        if n == "now": continue
        out = []
        for j in marks:
            d = (X[n] - X["now"])[:, j]; ok = mask & ~np.isnan(d); lo, hi = boot(d[ok], W[ok]); out.append(f"{'胜平负 比分 总进球 半全场'.split()[j]} {d[ok].mean():+.4f} [{lo:+.4f},{hi:+.4f}]" + ("" if j != 3 else f"({ok.sum()})"))
        print(f"{title:20s}{int(mask.sum()):6d} {n}: " + " | ".join(out))
seen = collections.defaultdict(list)
for m in ms:
    for t in info[m][2:4]: seen[(t, info[m][0])].append(info[m][1].value)
def was(t, l, k): return any(0 < k - x < 365 * DAY for x in seen.get((t, l), ()))
one = np.ones(len(ms), bool); at = lambda d: pd.Timestamp(d, tz="UTC").value
SOLD = ["亚冠乙","亚冠精英","亚运男足","巴甲","巴西杯","德乙","德国杯","德甲","意大利杯","意甲","挪超","日乙","日职","日联赛杯","欧冠","欧协联","欧国联","欧罗巴","沙职","法乙","法甲","澳超","瑞超","美职","芬超","英冠","英联赛杯","英超","英锦标赛","荷乙","荷兰杯","荷甲","葡超","西甲","解放者杯","韩职"]
show("全部", one); show("竞彩会开的赛事", np.isin(L, SOLD)); show("选参窗口 25-08～26-06", (K >= at("2025-08-01")) & (K < at("2026-07-01"))); show("留出窗口 26-07 起", K >= at("2026-07-01")); show("留出窗口里竞彩会开的", (K >= at("2026-07-01")) & np.isin(L, SOLD))
show("库里有竞彩行的", np.array([str(m).startswith("jc:") for m in ms])); show("五大联赛", np.isin(L, ["英超", "西甲", "意甲", "德甲", "法甲"])); show("欧冠", L == "欧冠", (0, 1)); show("欧罗巴", L == "欧罗巴", (0, 1)); show("欧协联", L == "欧协联", (0, 1)); show("亚冠精英", L == "亚冠精英", (0, 1)); show("国家队的赛事", np.isin(L, ["国际友谊赛", "欧国联", "世预赛欧洲区", "世预赛亚洲区", "世预赛南美区", "世界杯", "欧洲杯", "欧预赛", "亚洲杯", "非洲杯", "美洲杯", "金杯赛"]), (0, 1))
if len(sys.argv) > 2:
    for l, c in collections.Counter(L).most_common(80): show(l, L == l, (0,))
