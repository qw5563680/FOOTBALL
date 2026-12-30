"""读 late3.py 的结果：好处拆成三段——只有「有没有球员分」、猜的 11 人、真的 11 人；按两边都有数、只一边有数分开。用法：late3_sum.py <放 asof.npz 的目录> <table_real.pkl> <前缀> <份数>"""
import pickle, sys, numpy as np, pandas as pd
home, table, pre, parts = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta, L = Z["meta"], Z["league"][0::2].astype(bool); del Z
T = pickle.load(open(table, "rb")); REAL = T["real"]; zm = {m[0]: m for m in T["meta"]}; del T
R = sorted((r for p in range(parts) for r in pickle.load(open(f"{pre}_{p}.pkl", "rb"))["months"]), key=lambda r: r["month"]); j = np.concatenate([r["rows"] for r in R]); V = {x: np.concatenate([r[x] for r in R]).astype(float) for x in R[0] if "｜" in x}
lg = np.array([meta[i][1] for i in j]); dom = L[j]; ko = np.array([pd.Timestamp(meta[i][2]).tz_convert(None) for i in j], dtype="datetime64[ns]"); wk = ((ko - np.datetime64("2000-01-03")) / np.timedelta64(7, "D")).astype(int)
def val(i, who):
    m = zm[meta[i][0]]; return [((REAL.get((m[0], t)) or {}).get(who) or {}).get("players") is not None for t in (m[5], m[6])]
real, guess = (np.array([val(i, w) for i in j]) for w in ("real", "guess")); BIG = np.isin(lg, ["英超", "西甲", "意甲", "德甲", "法甲"])
W14 = "2024-08-26 2024-09-23 2024-10-28 2024-12-02 2024-12-16 2025-01-06 2025-01-13 2025-02-03 2025-02-24 2025-03-31 2025-04-21 2025-05-12 2025-06-16 2025-07-07".split(); w14 = np.zeros(len(j), bool)
for w in W14: w14 |= (ko >= np.datetime64(w)) & (ko < np.datetime64(w) + np.timedelta64(7, "D"))
def pair(a, b, m):
    out = []
    for q, t in enumerate(("胜平负", "比分")):
        d = (V[a][:, q] - V[b][:, q])[m]; f = pd.DataFrame(dict(w=wk[m], d=d)).groupby("w").d.agg(["sum", "count"]).to_numpy(); e = 1.96 * np.sqrt((f[:, 0] ** 2).sum() - f[:, 0].sum() ** 2 / len(f)) / len(d); out.append(f"{t} {d.mean():+.4f} [{d.mean() - e:+.4f},{d.mean() + e:+.4f}]")
    return "  ".join(out) + f"  主胜平均动 {100 * np.abs((V[a][:, 3] - V[b][:, 3])[m]).mean():.2f}"
for title, span in (("19 个月", np.ones(len(j), bool)), ("经理那 14 周", w14)):
    one, two = span & (real.sum(1) == 1), span & real.all(1)
    print(f"\n#### {title} {int(span.sum())} 场：真首发算得出首发实力差的，两边 {int(two.sum())}、只一边 {int(one.sum())}；这些里头猜的那份也算得出的边：{int(guess[two].sum())}／{2 * int(two.sum())}、{int((guess & real)[one].sum())}／{int(one.sum())}")
    for word, m in {"整段": span, "两边都有数": two, "五大": two & BIG, "别的联赛": two & dom & ~BIG, "非联赛、两边都有数": two & ~dom, "非联赛、只一边有数": one & ~dom, "联赛、只一边有数": one & dom}.items():
        if m.sum() < 20: print("==", word, int(m.sum()), "场，太少"); continue
        print("==", word, int(m.sum()), "场")
        for tag in (("（非联赛自己学）", "") if not word.endswith("五大") else ("",)):
            for a, b in (("只有「有没有」", "底：考的那场没有名单"), ("猜的，门都打开", "底：考的那场没有名单"), ("真的，门都打开", "底：考的那场没有名单"), ("真的，门都打开", "只有「有没有」"), ("真的，门都打开", "猜的，门都打开")):
                print(f"  {'非联赛自己学' if tag else '非联赛借联赛的'}｜{a} 减 {b}：", pair(f"{a}{tag}｜不拉", f"{b}{tag}｜不拉", m))
