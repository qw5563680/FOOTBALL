"""用法：size277.py <没改.npz> <改了.npz>：两边逐场胜平负差多少个点。只看大小，不看赛果。"""
import sys
import numpy as np
a, b = ({k: v for k, v in np.load(f).items()} for f in sys.argv[1:3])
FIVE = ("美职", "日职", "挪超", "瑞超", "芬超")
def had(m): return np.stack([np.tril(m, -1).sum((1, 2)), np.trace(m, axis1=1, axis2=2), np.triu(m, 1).sum((1, 2))], 1) * 100
weeks = sorted({k.split("|")[0] for k in a})
for w in weeks:
    ia, ib = list(a[w + "|id"]), list(b[w + "|id"]); both = [x for x in ia if x in set(ib)]
    print(w, "没改", len(ia), "场，改了", len(ib), "场，两边都有", len(both), "；只在一边的", sorted(set(ia) ^ set(ib))[:5])
    pa, pb = [ia.index(x) for x in both], [ib.index(x) for x in both]; lg = a[w + "|league"][pa]; five = np.isin(lg, FIVE)
    for kind in ("里面那一步", "老参数", "全打开"):
        d = np.abs(had(a[f"{w}|{kind}"][pa]) - had(b[f"{w}|{kind}"][pb])).max(1); top = (had(a[f"{w}|{kind}"][pa]).argmax(1) != had(b[f"{w}|{kind}"][pb]).argmax(1))
        print("  ", kind, "| 全部", len(d), "场：平均动", round(d.mean(), 3), "最多", round(d.max(), 2), both[int(d.argmax())], lg[int(d.argmax())], "首选变", int(top.sum()),
              "| 五个联赛", int(five.sum()), "场：平均", round(d[five].mean(), 3) if five.any() else "-", "最多", round(d[five].max(), 2) if five.any() else "-", "首选变", int(top[five].sum()), "| 别的：平均", round(d[~five].mean(), 3), "最多", round(d[~five].max(), 2))
