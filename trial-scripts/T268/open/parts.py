"""总进球猜得太散，散在哪：把猜的两队进球拆成「开放」（两边对数的平均，减掉同赛事平均）和「悬殊」（log cosh 半个对数差），看真的总进球各跟几成。泊松回归，1＝合适。用法：parts.py <jsonl> … [档=现在,o10,…]"""
import json, sys
import numpy as np
keys = next((a.split("=")[1].split(",") for a in sys.argv[1:] if a.startswith("档=")), ["现在"])
rows = [r for p in sys.argv[1:] if not p.startswith("档=") for r in map(json.loads, open(p, encoding="utf-8")) if "id" in r]
def glm(X, y, off):
    b = np.zeros(X.shape[1])
    for _ in range(50):
        mu = np.exp(off + X @ b); step = np.linalg.solve((X * mu[:, None]).T @ X, X.T @ (y - mu)); b += step
        if np.abs(step).max() < 1e-10: break
    mu = np.exp(off + X @ b); H = np.linalg.inv((X * mu[:, None]).T @ X); M = (X * ((y - mu) ** 2)[:, None]).T @ X; return b, np.sqrt(np.diag(H @ M @ H))
def show(title, part, key):
    if len(part) < 400: return
    h, a = (np.array([r["m"][key][i] for r in part]) for i in (-2, -1)); g = np.array([r["goals"] for r in part], float); y = g.sum(1); lg = np.array([r["league"] for r in part])
    m, d = (np.log(h) + np.log(a)) / 2, (np.log(h) - np.log(a)) / 2; c = np.log(np.cosh(d)); mid = np.zeros(len(m))
    for l in np.unique(lg): k = lg == l; mid[k] = m[k].mean()
    b, e = glm(np.column_stack([np.ones(len(y)), m - mid, c, mid - mid.mean()]), y, np.full(len(y), np.log(2) + mid.mean()))
    s, se = glm(np.column_stack([np.ones(len(y)), d]), g[:, 0], m) if False else (None, None)
    print(f"{key:<4}{title:<6}{len(part):>6} 场  常数 {b[0]:+.3f}±{e[0]:.3f}  开放 {b[1]:.2f}±{e[1]:.2f}（散 {(m - mid).std():.3f}）  悬殊 {b[2]:.2f}±{e[2]:.2f}（散 {c.std():.3f}）  赛事之间 {b[3]:.2f}±{e[3]:.2f}（散 {mid.std():.3f}）")
K = {"league": "联赛", "cup": "国内杯", "uefa": "欧战", "national": "国家队", "other": "别的"}
for key in keys:
    show("全部", rows, key)
    for k, t in K.items(): show(t, [r for r in rows if r["kind"] == k], key)
