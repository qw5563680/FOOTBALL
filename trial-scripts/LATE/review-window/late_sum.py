"""读 late.py 的结果。范围两种算法都给：按周归堆的标准误 × 1.96；按周整块重抽 2,000 次。用法：late_sum.py <放 asof.npz 的目录> <前缀> <份数>"""
import pickle, sys, numpy as np, pandas as pd
home, pre, parts = sys.argv[1], sys.argv[2], int(sys.argv[3]); Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta, L = Z["meta"], Z["league"][0::2].astype(bool); del Z
packs = [pickle.load(open(f"{pre}_{p}.pkl", "rb")) for p in range(parts)]; R = sorted((r for q in packs for r in q["months"]), key=lambda r: r["month"]); keys = [x for x in R[0] if "｜" in x]
j = np.concatenate([r["rows"] for r in R]); V = {x: np.concatenate([r[x] for r in R]).astype(float) for x in keys}; G = {x: np.concatenate([r[x] for r in R]) for x in ("has", "listed", "same", "real_minutes", "guess_minutes")}
lg = np.array([meta[i][1] for i in j]); dom = L[j]; ko = np.array([pd.Timestamp(meta[i][2]).tz_convert(None) for i in j], dtype="datetime64[ns]"); wk = ((ko - np.datetime64("2000-01-03")) / np.timedelta64(7, "D")).astype(int)
both = G["has"].all(1); BIG = np.isin(lg, ["英超", "西甲", "意甲", "德甲", "法甲"]); EURO = np.isin(lg, ["欧冠", "欧罗巴", "欧协联", "亚冠精英", "亚冠乙", "解放者杯", "南美杯", "亚冠"])
NATION = np.array([any(w in x for w in ("世预赛", "欧国联", "欧洲杯", "美洲杯", "非洲杯", "国际友谊赛", "世界杯", "欧预赛", "系列赛", "亚洲杯")) and "俱" not in x for x in lg]); CUP = ~dom & ~EURO & ~NATION
rng = np.random.default_rng(7)
def ci(d, m):
    f = pd.DataFrame(dict(w=wk[m], d=d)).groupby("w").d.agg(["sum", "count"]).to_numpy(); e = 1.96 * np.sqrt((f[:, 0] ** 2).sum() - f[:, 0].sum() ** 2 / len(f)) / len(d)
    pick = rng.integers(0, len(f), (2000, len(f))); s = f[pick].sum(1); q = np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5]); return d.mean(), e, q
def pair(a, b, m):
    out = []
    for q, t in enumerate(("胜平负", "比分", "总进球")): x, e, z = ci((V[a][:, q] - V[b][:, q])[m], m); out.append(f"{t} {x:+.4f} [{x - e:+.4f},{x + e:+.4f}] 重抽[{z[0]:+.4f},{z[1]:+.4f}]")
    return "  ".join(out)
print("月", R[0]["month"], "到", R[-1]["month"], "共", len(j), "场；两边都有真首发", int(both.sum()))
NEW = ("真的，照猜的学、要有名单", "真的，照猜的学、不要求名单", "真的，学也用真的", "猜的＋真首发平时踢多少", "真的＋真首发平时踢多少")
for word, m in {"全部（两边都有真首发）": both, "五大": both & BIG, "别的联赛": both & dom & ~BIG, "欧战和洲际": both & EURO, "国内杯赛": both & CUP, "国家队": both & NATION}.items():
    if m.sum() < 30: print("\n==", word, int(m.sum()), "场，太少"); continue
    print(f"\n== {word}：{int(m.sum())} 场，{len(set(wk[m]))} 周；猜对 {np.nanmean(G['same'][m]):.2f} 个；真首发平时踢多少 {np.nanmean(G['real_minutes'][m]):.2f} 人，猜的 {np.nanmean(G['guess_minutes'][m]):.2f} 人")
    for way in ("不拉", "照旧拉"):
        for a in NEW: print(f"  {way}｜{a} 减 猜的：", pair(f"{a}｜{way}", f"猜的｜{way}", m))
gap = np.abs((G["real_minutes"] - G["guess_minutes"])[:, 0] - (G["real_minutes"] - G["guess_minutes"])[:, 1])
for cut in (1.5, 2.5, 3.5):
    m = both & (gap >= cut)
    if m.sum() >= 30: print(f"\n== 真首发比猜的差得多（两边相差 {cut} 个踢满的人以上）：{int(m.sum())} 场"); [print(f"  不拉｜{a} 减 猜的：", pair(f"{a}｜不拉", "猜的｜不拉", m)) for a in NEW[1:]]
y = np.array([meta[i][3] > meta[i][4] for i in j]); a, b = "猜的｜不拉", "真的＋真首发平时踢多少｜不拉"; move = V[b][:, 3] - V[a][:, 3]; print("\n主胜动了多少（不拉）：中位", round(100 * float(np.median(np.abs(move[both]))), 2), "个点；动 3 个点以上", int((both & (np.abs(move) >= .03)).sum()), "场；动 5 个点以上", int((both & (np.abs(move) >= .05)).sum()), "场")
for lo, hi in ((-1, -.05), (-.05, -.02), (.02, .05), (.05, 1)):
    c = both & (move >= lo) & (move < hi)
    if c.sum(): print(f"  动 {100 * lo:.0f}～{100 * hi:.0f}：{int(c.sum())} 场，猜的说 {100 * V[a][c, 3].mean():.1f}，真的说 {100 * V[b][c, 3].mean():.1f}，真主胜 {100 * y[c].mean():.1f}")
