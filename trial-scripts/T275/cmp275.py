"""拿两份 try275b.py 的出口比：开关关着的四份必须和没有这个开关的底子逐字节一样；开着的四份看动了多少。
用法：cmp275.py <新.npz> <旧.npz> <周一>"""
import sys
import numpy as np
new, old, week = (dict(np.load(sys.argv[1])), dict(np.load(sys.argv[2])), sys.argv[3])
assert (new[f"{week}|id"] == old[f"{week}|id"]).all()
def had(m): return np.stack((np.tril(m, -1).sum((1, 2)), np.trace(m, axis1=1, axis2=2), np.triu(m, 1).sum((1, 2))), 1) * 100
for key in ("开着拉开", "不拉开", "开着拉开全", "不拉开全"):
    a, b = new[f"{week}|{key}"], old[f"{week}|{key}"]
    on = new[f"{week}|{key}＋平局"]
    p, q = had(a), had(on); gap = np.abs(p - q).max(1)
    print(key, "关着和没有开关的一样", a.tobytes() == b.tobytes(), len(a), "场；开着：动了的", int((gap > 1e-9).sum()), "场，最多动", round(gap.max(), 2), "个点；平局平均", round(p[:, 1].mean(), 2), "→", round(q[:, 1].mean(), 2), "；首选换了", int((p.argmax(1) != q.argmax(1)).sum()), "场")
