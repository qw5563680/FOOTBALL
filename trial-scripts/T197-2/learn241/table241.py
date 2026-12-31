"""国内 241 个补进来，现在的模型、新模型各变多少。用法：table241.py <merge.pkl>（没加＝两份名单都接上、没有 241 个；加上＝再加 241 个）"""
import pickle, sys
import numpy as np, pandas as pd
info, res, names, move = pickle.load(open(sys.argv[1], "rb"))
d = pd.DataFrame(info, columns="id league day h0 a0 h1 a1 nh0 na0 nh1 na1 hg ag".split()); day = pd.to_datetime(d.day)
week = day.dt.strftime("%G-%V").values; more = np.maximum(d.nh1 - d.nh0, d.na1 - d.na0).values
sold = "英超 英冠 英甲 德甲 德乙 意甲 西甲 法甲 法乙 荷甲 荷乙 葡超 挪超 瑞超 芬超 日职 日乙 韩职 澳超 美职 巴甲 沙职 欧冠 欧罗巴 欧协联 英足总杯 英联赛杯 英锦标赛 德国杯 意大利杯 西国王杯 法国杯 葡萄牙杯 荷兰杯 日天皇杯 日联赛杯 解放者杯".split()
def cell(mask, k):
    A, B = res[k, "没加"][mask], res[k, "加上"][mask]; rng = np.random.default_rng(1); w = pd.factorize(week[mask])[0]; W = w.max() + 1; cnt = np.bincount(w, minlength=W); out = []
    for j in (0, 1):
        x = 100 * (B[:, j] - A[:, j]); s = np.bincount(w, x, W); pick = rng.integers(0, W, (2000, W)); lo, hi = np.percentile(s[pick].sum(1) / np.maximum(cnt[pick].sum(1), 1), [2.5, 97.5])
        out.append(f"{x.mean():+.2f}（{lo:+.2f} 到 {hi:+.2f}）".replace("-", "−"))
    mv = 100 * np.abs(B[:, 3:6] - A[:, 3:6]).max(1)
    return *out, f"{int(A[:, 2].sum()):,} → {int(B[:, 2].sum()):,}", f"{mv.mean():.2f}／{mv.max():.1f}"
rows = [("全部", np.ones(len(d), bool)), ("有一边多出老比赛的", more > 0), ("两边都没多出的", more == 0), ("竞彩常卖的 37 个赛事", d.league.isin(sold).values)] + [(x, (d.league == x).values) for x in ("欧冠", "欧罗巴", "欧协联", "解放者杯")]
print("| 哪些场 | 场数 | 胜平负 | 比分 | 首选对 | 动几个点（平均／最多） |\n|---|---|---|---|---|---|")
for k, title in (("正式", "**现在每天在用的模型**"), ("新模型里层", "**新模型里面那一层**")):
    print(f"| {title} | | | | | |")
    for name, mask in rows: print(f"| {name} | {int(mask.sum()):,} | " + " | ".join(cell(mask, k)) + " |")
print(len(sold), sorted(set(d.day))[0], sorted(set(d.day))[-1])
