"""新模型（b、b全，力道 1）猜的总进球要是整个往同一赛事的平均收 k 倍，总进球的对数损失能少多少（只估天花板）。用法：room.py <a2.jsonl> <库>"""
import collections, json, math, sqlite3, sys
import numpy as np
rows = [r for r in map(json.loads, open(sys.argv[1], encoding="utf-8")) if "id" in r]; con = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True); real = {}
for i in range(0, len(rows), 500):
    part = [r["id"] for r in rows[i:i + 500]]; real.update({k: h + a for k, h, a in con.execute(f"select match_id, home_goals, away_goals from results where match_id in ({','.join('?' * len(part))})", part)})
g = np.array([real[r["id"]] for r in rows], float); lg = np.array([r["league"] for r in rows])
for title, pick in (("全部", np.ones(len(rows), bool)), ("联赛", np.array([r["kind"] == "league" for r in rows])), ("别的", np.array([r["kind"] != "league" for r in rows]))):
    for name in ("b", "b全"):
        T = np.array([r["s"][f"{name}|1"][3] for r in rows]); m = np.zeros(len(T))
        for l in np.unique(lg): m[lg == l] = T[lg == l].mean()
        loss = lambda k: (lambda e: (e - g * np.log(e))[pick])(m + k * (T - m)); base = loss(1.0); out = []
        for k in (0.9, 0.8, 0.7, 0.6, 0.5, 0.3): d = loss(k) - base; out.append(f"{k}: {d.mean():+.4f}±{d.std() / math.sqrt(len(d)):.4f}")
        print(title, pick.sum(), name, " ".join(out))
