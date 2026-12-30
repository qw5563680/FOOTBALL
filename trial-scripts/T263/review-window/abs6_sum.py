"""读 abs6.py 的结果，按周算波动。用法（PYTHONPATH=src）：abs6_sum.py <放 asof.npz 的目录> <前缀> <份数>"""
import pickle, sys, numpy as np, pandas as pd
home, pre, parts = sys.argv[1], sys.argv[2], int(sys.argv[3]); Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta = Z["meta"]; del Z
packs = [pickle.load(open(f"{pre}_{p}.pkl", "rb")) for p in range(parts)]; names = packs[0]["names"]; R = sorted((r for q in packs for r in q["months"]), key=lambda r: r["month"]); keys = [x for x in R[0] if "｜" in x]
j = np.concatenate([r["rows"] for r in R]); V = {x: np.concatenate([r[x] for r in R]).astype(float) for x in keys}; listed = np.concatenate([r["listed"] for r in R]); miss = np.concatenate([r["missing"] for r in R]); lg = np.array([meta[i][1] for i in j])
ko = np.array([pd.Timestamp(meta[i][2]).tz_convert(None) for i in j], dtype="datetime64[ns]"); wk = ((ko - np.datetime64("2000-01-03")) / np.timedelta64(7, "D")).astype(int); BIG = np.isin(lg, ["英超", "西甲", "意甲", "德甲", "法甲"]); UCL = lg == "欧冠"
y = np.array([(meta[i][3] > meta[i][4], meta[i][3] == meta[i][4]) for i in j])
def ci(d, m): w = pd.Series(d).groupby(wk[m]).sum().to_numpy(); return d.mean(), 1.96 * np.sqrt((w ** 2).sum() - w.sum() ** 2 / len(w)) / len(d)
def pair(a, b, m):
    out = []
    for q, t in enumerate(("胜平负", "比分", "总进球")): x, e = ci((V[a][:, q] - V[b][:, q])[m], m); out.append(f"{t} {x:+.4f} [{x - e:+.4f},{x + e:+.4f}]")
    return "  ".join(out)
heavy = listed & (np.abs(miss[:, 0] - miss[:, 1]) >= 2)
print("月", R[0]["month"], "到", R[-1]["month"], len(R), "个月；共", len(j), "场")
groups = {"全部": np.ones(len(j), bool), "两边都有名单": listed, "其中五大": listed & BIG, "其中欧冠": listed & UCL, "两边差两个踢满的人以上": heavy, "没有名单的": ~listed}
for word, m in groups.items():
    print(f"\n== {word}：{int(m.sum())} 场")
    for way in ("照旧拉", "不拉"):
        for a, b in (("只有猜首发", "不看缺阵"), ("附一不带第五样", "不看缺阵"), ("单子写的（五样）", "不看缺阵"), ("只看缺的人踢多少", "不看缺阵"), ("单子写的（五样）", "附一不带第五样"), ("不看缺阵", "人员整块不要")): print(f"  {way}｜{a} 减 {b}：", pair(f"{a}｜{way}", f"{b}｜{way}", m))
    print("  单子写的：不拉 减 照旧拉：", pair("单子写的（五样）｜不拉", "单子写的（五样）｜照旧拉", m)); print("  不看缺阵：不拉 减 照旧拉：", pair("不看缺阵｜不拉", "不看缺阵｜照旧拉", m))
    print("  主胜 猜", *(f"{x}{w} {100 * V[f'{x}｜{w}'][m, 3].mean():.1f}" for x in ("不看缺阵", "单子写的（五样）") for w in ("照旧拉", "不拉")), "真 %.1f" % (100 * y[m, 0].mean()))
print("\n两边缺人差得多的那些场，主胜往哪边动、动对了没有（单子写的 减 不看缺阵）")
for w in ("照旧拉", "不拉"):
    move = V[f"单子写的（五样）｜{w}"][:, 3] - V[f"不看缺阵｜{w}"][:, 3]
    for lo, hi in ((-1, -.05), (-.05, -.02), (.02, .05), (.05, 1)):
        c = listed & (move >= lo) & (move < hi)
        if c.sum(): print(f"  {w} 动 {100 * lo:.0f}～{100 * hi:.0f} 个点：{int(c.sum())} 场，不看缺阵猜 {100 * V[f'不看缺阵｜{w}'][c, 3].mean():.1f}，看了猜 {100 * V[f'单子写的（五样）｜{w}'][c, 3].mean():.1f}，真主胜 {100 * y[c, 0].mean():.1f}")
C = np.array([r["coef"]["单子写的（五样）", True] for r in R]); print("\n联赛学到的系数（最早、最晚、平均），每多缺一个踢满的人：")
for x in ("own_absent_minutes", "other_absent_minutes", "expected_own_attack", "expected_other_defense", "own_today_attack", "other_today_defense"): z = C[:, names.index(x)]; print("  ", x, np.round([z[0], z[-1], z.mean()], 4))
