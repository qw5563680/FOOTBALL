"""T275 整库一周：开着以后，各类比赛各动了几场、动多少；不是联赛的，每个总进球数的机会变没变（变了的就是认出来的两回合第二场）。
用法：kinds275e.py <新.npz> <库> <周一>"""
import sqlite3, sys
import numpy as np
from zucai.predict.goal_pricing.same_level_form import competition_kind
new, w = dict(np.load(sys.argv[1])), sys.argv[3]; ids = new[w + "|id"]
con = sqlite3.connect("file:" + sys.argv[2] + "?mode=ro&immutable=1", uri=True)
lg = dict(con.execute("select match_id,league from matches where match_id in (%s)" % ",".join("?" * len(ids)), [str(x) for x in ids]))
kind = np.array([competition_kind(lg[str(x)]) for x in ids]); TOT = np.add.outer(np.arange(10), np.arange(10)).ravel()
def had(m): return np.stack((np.tril(m, -1).sum((1, 2)), np.trace(m, axis1=1, axis2=2), np.triu(m, 1).sum((1, 2))), 1) * 100
def totals(m): return np.stack([m.reshape(len(m), -1)[:, TOT == t].sum(1) for t in range(19)], 1)
wide = np.abs(np.subtract.outer(np.arange(10), np.arange(10))) >= 3
for key in ("开着拉开", "不拉开", "开着拉开全", "不拉开全"):
    a, b = new[f"{w}|{key}"], new[f"{w}|{key}＋平局"]; p, q = had(a), had(b); gap = np.abs(p - q).max(1); d = q[:, 1] - p[:, 1]; shift = np.abs(totals(a) - totals(b)).max(1)
    second = (kind != "league") & (shift > 1e-9); print(key, len(ids), "场，动了的", int((np.abs(a - b).max((1, 2)) > 1e-12).sum()), "｜胜平负最多动", round(gap.max(), 2), "平局平均", round(p[:, 1].mean(), 2), "→", round(q[:, 1].mean(), 2), "｜首选换了", int((p.argmax(1) != q.argmax(1)).sum()))
    for name in ("league", "cup", "uefa", "national", "other"):
        m = (kind == name) & ~second
        if m.any(): print("   ", name, int(m.sum()), "场｜平局变多", int((d[m] > 1e-9).sum()), "变少", int((d[m] < -1e-9).sum()), "｜最多动", round(gap[m].max(), 2), "平均动", round(gap[m].mean(), 2), "｜平局", round(p[m, 1].mean(), 2), "→", round(q[m, 1].mean(), 2), "｜赢三个以上", round(100 * a[m][:, wide].sum(1).mean(), 2), "→", round(100 * b[m][:, wide].sum(1).mean(), 2), "｜每个总进球数的机会最多差", f"{shift[m].max():.1e}")
    print("    两回合第二场", int(second.sum()), "场｜平局变少", int((d[second] < 0).sum()), "｜最多动", round(gap[second].max(), 2), {str(k): int((kind[second] == k).sum()) for k in np.unique(kind[second])})
