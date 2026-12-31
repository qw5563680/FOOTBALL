"""merge.pkl → 加上名单以后准了多少。损失都是每 100 场（负数＝更准）；区间按「周」成组抽。"""
import json, pickle, sys
import numpy as np, pandas as pd
from collections import defaultdict
info, res, names, move = pickle.load(open(sys.argv[1], "rb")); d = pd.DataFrame(info, columns="id league day h0 a0 h1 a1 nh0 na0 nh1 na1 hg ag".split()); day = pd.to_datetime(d.day); week = day.dt.strftime("%G-%V").values
def line(mask, label, k):
    A, B = res[k, "没加"][mask], res[k, "加上"][mask]; n = len(A)
    if not n: return
    out = [f"{label:<26}{n:>6}"]; rng = np.random.default_rng(1); w = pd.factorize(week[mask])[0]; W = w.max() + 1; cnt = np.bincount(w, minlength=W)
    for j, t in ((0, "胜平负"), (1, "比分")):
        x = 100 * (B[:, j] - A[:, j]); s = np.bincount(w, x, W); pick = rng.integers(0, W, (2000, W)); m = s[pick].sum(1) / np.maximum(cnt[pick].sum(1), 1); lo, hi = np.percentile(m, [2.5, 97.5]); out.append(f"{t} {x.mean():+.2f}（{lo:+.2f}～{hi:+.2f}）")
    move_ = 100 * np.abs(B[:, 3:6] - A[:, 3:6]).max(1); out.append(f"猜中 {int(A[:, 2].sum())}→{int(B[:, 2].sum())}  动 平均 {move_.mean():.2f} 最多 {move_.max():.1f}"); print("  ".join(out))
dh, da = d.nh1 - d.nh0, d.na1 - d.na0; more = np.maximum(dh, da).values; big = (np.maximum(dh / d.nh0.clip(lower=1), da / d.na0.clip(lower=1))).values
for k in ("正式", "新模型里层"):
    print("=====", k); mv = 100 * np.abs(res[k, "加上"][:, 3:6] - res[k, "没加"][:, 3:6]).max(1)
    line(np.ones(len(d), bool), "全部", k)
    for a, b in ((0, 1), (1, 3), (3, 6), (6, 100)): line((mv >= a) & (mv < b), f"动了 {a}～{b} 个点的", k)
    line(more == 0, "两边都没多出比赛", k); line(more > 0, "有一边多出比赛", k)
    for lo, hi in ((1, 30), (30, 100), (100, 2000)): line((more >= lo) & (more < hi), f"多出 {lo}～{hi} 场", k)
    line((np.minimum(d.nh0, d.na0).values < 40) & (more >= 40), "一边原来不到40场、多出40＋", k)
if len(sys.argv) > 2:
    P = json.load(open(sys.argv[2], encoding="utf-8")); league = d.league.values; season = np.where(day.dt.month >= 7, day.dt.year, day.dt.year - 1)
    print("\n===== 刚升、刚降的队（到新一级的头一季）")
    for k in ("正式", "新模型里层"):
        print("--", k); allm = np.zeros(len(d), bool)
        for x in P:
            c = set(x["clubs"]); s = season if x["kind"] == "欧" else day.dt.year.values
            m = (league == x["league"]) & (s == x["season"]) & np.array([(a in c) or (b in c) for a, b in zip(d.h1, d.a1)])
            if m.sum() == 0: continue
            allm |= m; line(m, f'{x["what"]} {x["season"]}', k)
        for w in ("刚升上来", "刚降下来"):
            m = np.zeros(len(d), bool)
            for x in P:
                if not x["what"].startswith(w): continue
                c = set(x["clubs"]); s = season if x["kind"] == "欧" else day.dt.year.values; m |= (league == x["league"]) & (s == x["season"]) & np.array([(a in c) or (b in c) for a, b in zip(d.h1, d.a1)])
            line(m, w + " 合起来", k)
            half = m & (day.dt.month.between(8, 10).values); line(half, w + " 8～10 月", k)
