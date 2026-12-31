import json, pickle, sys
import numpy as np, pandas as pd
src = open(sys.argv[1].replace("merge.pkl", "look.py"), encoding="utf-8").read().split("dh, da =")[0]; exec(src)
base, league = res["正式", "没接"], d.league.values
SOLD = "英超 英冠 英甲 德甲 德乙 意甲 西甲 法甲 法乙 荷甲 荷乙 葡超 挪超 瑞超 芬超 日职 日乙 韩职 澳超 美职 巴甲 沙职 欧冠 欧罗巴 欧协联 英足总杯 英联赛杯 英锦标赛 德国杯 意大利杯 西国王杯 法国杯 葡萄牙杯 荷兰杯 日天皇杯 日联赛杯 解放者杯".split()
def one(mask, label):
    out = [f"{label:<14}{int(mask.sum()):>6} 中 {int(base[mask][:, 2].sum())}"]; w = pd.factorize(week[mask])[0]; W = w.max() + 1; cnt = np.bincount(w, minlength=W); rng = np.random.default_rng(1); pick = rng.integers(0, W, (2000, W))
    for name, key in (("只接队", ("正式", "接上")), ("只分高低", ("新模型里层", "没接")), ("两样都有", ("新模型里层", "接上"))):
        r = res[key][mask]; s = []
        for j in (0, 1):
            x = 100 * (r[:, j] - base[mask][:, j]); t = np.bincount(w, x, W); m = t[pick].sum(1) / np.maximum(cnt[pick].sum(1), 1); s.append(f"{x.mean():+.2f}({np.percentile(m, 2.5):+.2f},{np.percentile(m, 97.5):+.2f})")
        out.append(f"{name} {'|'.join(s)} 中 {int(r[:, 2].sum())}")
    print("  ".join(out))
print("都和今天每天在用的比（正式、没接），每 100 场，负数＝更准；胜平负|比分")
one(np.ones(len(d), bool), "全部"); one(np.isin(league, SOLD), "竞彩常卖的")
for lg in SOLD: one(league == lg, lg)
