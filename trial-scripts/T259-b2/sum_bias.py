"""总进球：猜的平均和真的平均，按月、按赛事类别。用法：sum.py <b1.jsonl> …"""
import collections, json, sys
import numpy as np
rows, months = [], []
for p in sys.argv[1:]:
    for l in open(p, encoding="utf-8"):
        r = json.loads(l); (rows if "id" in r else months).append(r)
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}; KEYS = list(rows[0]["m"])
def show(name, part):
    if len(part) < 40: return
    g = np.array([sum(r["goals"]) for r in part], float); weeks = [r["at"][:7] for r in part]
    out = f"{name:<12} {len(part):>6} 场 真 {g.mean():.3f}"
    for k in KEYS:
        e = np.array([sum(r["m"][k][:2]) for r in part]); d = e - g; by = collections.defaultdict(list)
        for w, x in zip(weeks, d): by[w].append(x)
        s = np.array([sum(v) for v in by.values()]); n = np.array([len(v) for v in by.values()]); se = np.sqrt(((s - n * d.mean()) ** 2).sum() * len(s) / max(1, len(s) - 1)) / n.sum()
        out += f"  {k} {e.mean():.3f}（多 {d.mean():+.3f}±{max(se, d.std() / len(d) ** .5):.3f}）"
    o = np.array([r["m"][KEYS[0]][2] for r in part]); print(out, f" 三球起 真 {np.mean(g >= 3) * 100:.1f} 猜 {o.mean() * 100:.1f}")
show("全部", rows)
for kind in ("league", "cup", "uefa", "national", "other"): show(kind, [r for r in rows if r["kind"] == kind])
show("五大", [r for r in rows if r["league"] in BIG])
for m in sorted({r["at"][:7] for r in rows}): show(m + " 联赛", [r for r in rows if r["at"][:7] == m and r["kind"] == "league"])
C = collections.defaultdict(list)
for r in rows: C[r["league"]].append(r)
for l, part in sorted(C.items(), key=lambda x: -len(x[1]))[:int(26)]: show(l, part)
