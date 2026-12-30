"""读 late2.py 的结果：和「考的那场没有名单」的底比；19 个月整段、经理那 14 周各出一遍。用法：late2_sum.py <放 asof.npz 的目录> <前缀> <份数>"""
import pickle, sys, numpy as np, pandas as pd
home, pre, parts = sys.argv[1], sys.argv[2], int(sys.argv[3]); Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta, L = Z["meta"], Z["league"][0::2].astype(bool); del Z
R = sorted((r for p in range(parts) for r in pickle.load(open(f"{pre}_{p}.pkl", "rb"))["months"]), key=lambda r: r["month"]); j = np.concatenate([r["rows"] for r in R]); V = {x: np.concatenate([r[x] for r in R]).astype(float) for x in R[0] if "｜" in x}
has, listed = (np.concatenate([r[x] for r in R]) for x in ("has", "listed")); lg = np.array([meta[i][1] for i in j]); dom = L[j]; ko = np.array([pd.Timestamp(meta[i][2]).tz_convert(None) for i in j], dtype="datetime64[ns]"); wk = ((ko - np.datetime64("2000-01-03")) / np.timedelta64(7, "D")).astype(int)
BIG = np.isin(lg, ["英超", "西甲", "意甲", "德甲", "法甲"]); any_, both = has.any(1), has.all(1)
W14 = "2024-08-26 2024-09-23 2024-10-28 2024-12-02 2024-12-16 2025-01-06 2025-01-13 2025-02-03 2025-02-24 2025-03-31 2025-04-21 2025-05-12 2025-06-16 2025-07-07".split(); w14 = np.zeros(len(j), bool)
for w in W14: w14 |= (ko >= np.datetime64(w)) & (ko < np.datetime64(w) + np.timedelta64(7, "D"))
def pair(a, b, m):
    out = []
    for q, t in enumerate(("胜平负", "比分", "总进球")):
        d = (V[a][:, q] - V[b][:, q])[m]; f = pd.DataFrame(dict(w=wk[m], d=d)).groupby("w").d.agg(["sum", "count"]).to_numpy(); e = 1.96 * np.sqrt((f[:, 0] ** 2).sum() - f[:, 0].sum() ** 2 / len(f)) / len(d); out.append(f"{t} {d.mean():+.4f} [{d.mean() - e:+.4f},{d.mean() + e:+.4f}]")
    return "  ".join(out) + f"  主胜平均动 {100 * np.abs((V[a][:, 3] - V[b][:, 3])[m]).mean():.2f} 个点"
for title, span in (("19 个月", np.ones(len(j), bool)), ("经理那 14 周", w14)):
    print(f"\n#### {title}：{int(span.sum())} 场；至少一边有真首发 {int((span & any_).sum())}，两边都有 {int((span & both).sum())}；其中两边都有名单 {int((span & both & listed.all(1)).sum())}")
    for word, m in {"整段": span, "两边都有真首发": span & both, "其中五大": span & both & BIG, "别的联赛": span & both & dom & ~BIG, "杯赛欧战国家队": span & both & ~dom, "两边都有真首发、可两边都没有名单": span & both & ~listed.any(1)}.items():
        if m.sum() < 20: print("==", word, int(m.sum()), "场，太少"); continue
        print("==", word, int(m.sum()), "场")
        for way in ("不拉", "照旧拉"):
            for a in ("猜的，考的那场也有名单", "真的，照猜的学", "真的，学只用有名单的真首发", "真的，学也用真的", "真的，学也用真的（非联赛自己学）"):
                b = "底：考的那场没有名单" + ("（非联赛自己学）" if "自己学" in a else ""); print(f"  {way}｜{a} 减 底：", pair(f"{a}｜{way}", f"{b}｜{way}", m))
