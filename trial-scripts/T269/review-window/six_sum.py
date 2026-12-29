"""读 stack6.py 的结果，按周算波动。用法（PYTHONPATH=src）：six_sum.py <放 asof.npz 的目录> <stack6 输出的前缀，后面接 _0.pkl> <份数>"""
import pickle, sys, numpy as np, pandas as pd
from zucai.predict.goal_pricing.same_level_form import competition_kind
home, pre, parts = sys.argv[1], sys.argv[2], int(sys.argv[3]); Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta = Z["meta"]; L = Z["league"][::2].astype(bool); del Z
R = [r for p in range(parts) for r in pickle.load(open(f"{pre}_{p}.pkl", "rb"))]; R.sort(key=lambda r: r["month"]); names = [k for k in R[0] if k not in ("month", "rows", "spread", "slope", "league")]
j = np.concatenate([r["rows"] for r in R]); V = {k: np.concatenate([r[k] for r in R]).astype(float) for k in names}; lg = np.array([meta[i][1] for i in j]); kind = np.array([competition_kind(x) for x in lg]); dom = L[j]
ko = np.array([pd.Timestamp(meta[i][2]).tz_convert(None) for i in j], dtype="datetime64[ns]"); wk = ((ko - np.datetime64("2000-01-03")) / np.timedelta64(7, "D")).astype(int); mon = ko.astype("datetime64[M]")
y = np.array([meta[i][3] > meta[i][4] for i in j]); BIG = np.isin(lg, ["英超", "西甲", "意甲", "德甲", "法甲"])
def ci(d, m): w = pd.Series(d).groupby(wk[m]).sum().to_numpy(); return d.mean(), 1.96 * np.sqrt((w ** 2).sum() - w.sum() ** 2 / len(w)) / len(d)
def pair(a, b, m=None):
    m = np.ones(len(j), bool) if m is None else m; out = []
    for q, t in enumerate(("胜平负", "比分", "总进球")): x, e = ci((V[a][:, q] - V[b][:, q])[m], m); out.append(f"{t} {x:+.4f} [{x - e:+.4f},{x + e:+.4f}]")
    return "  ".join(out)
def months(a, b): return " ".join(f"{t}{int((pd.Series(V[a][:, q] - V[b][:, q]).groupby(mon).mean() < 0).sum())}" for q, t in enumerate(("胜平负", "比分", "总进球"))) + f"/{len(R)}"
print("共", len(j), "场，五大", int(BIG.sum()), "；真主胜 %.1f，五大 %.1f" % (100 * y.mean(), 100 * y[BIG].mean())); print("平均损失（胜平负 / 比分 / 总进球）、平均主胜（全部 / 五大）")
for k in names: print("  %-22s %.4f %.4f %.4f   %.1f %.1f" % (k, *V[k][:, :3].mean(0), 100 * V[k][:, 3].mean(), 100 * V[k][BIG, 3].mean()))
for f in ("没有近况", "该进球近况", "全带上"):
    print("\n==", f); todo = [("d 不拉", "b 现在"), ("f 底先拉开", "b 现在"), ("f 底先拉开", "d 不拉")]
    if f != "没有近况": todo += [("e a不拉", "a 现在"), ("g a底先拉开", "a 现在"), ("g a底先拉开", "e a不拉"), ("e a不拉", "d 不拉"), ("a 现在", "b 现在")]
    for a, b in todo:
        a_, b_ = f"{f}｜{a}", f"{f}｜{b}"; print(f"  {a} 减 {b}：", pair(a_, b_), " 变准的月", months(a_, b_)); print("       五大", pair(a_, b_, BIG)); print("       联赛", pair(a_, b_, dom)); print("       其余", pair(a_, b_, ~dom))
print("\n各样东西值多少（全带上 减 没有近况；b 类）")
for w in ("b 现在", "d 不拉", "f 底先拉开"): print("  ", w, pair(f"全带上｜{w}", f"没有近况｜{w}"), "| 五大", pair(f"全带上｜{w}", f"没有近况｜{w}", BIG))
print("\n和里层自己报的比"); 
for w in ("没有近况", "该进球近况", "全带上"):
    for k in ("b 现在", "d 不拉", "f 底先拉开"): print("  ", w, k, pair(f"{w}｜{k}", "里层自己报的"))
print("\n猜的主胜分档：猜 / 真"); 
for k in ("全带上｜b 现在", "全带上｜d 不拉", "全带上｜f 底先拉开", "全带上｜a 现在", "全带上｜e a不拉"):
    p = V[k][:, 3]; print("  %-20s" % k, "  ".join("%.0f/%.0f(%d)" % (100 * p[c].mean(), 100 * y[c].mean(), c.sum()) for lo, hi in ((0, .15), (.15, .3), (.3, .45), (.45, .6), (.6, .75), (.75, 1)) for c in [(p >= lo) & (p < hi)] if c.sum()))
print("\na 学到的（截距、实力乘几、缺人加成），联赛 / 其余，各月平均")
for f in ("该进球近况", "全带上"):
    for k in ("a", "g"): print("  ", f, k, *(np.array([r["slope"][f, k, dm] for r in R]).mean(0).round(3).tolist() for dm in (True, False)))
