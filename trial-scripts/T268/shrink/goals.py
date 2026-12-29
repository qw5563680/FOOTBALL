"""每个松紧猜的总进球、和真的比；分成「总进球」和「两队差」两半看松紧影响哪一半。用法：goals.py <a2.jsonl> <库>"""
import collections, json, sqlite3, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]; rows = [r for r in rows if "id" in r]
con = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True); real = {}
for i in range(0, len(rows), 500):
    part = [r["id"] for r in rows[i:i + 500]]
    real.update({k: (h, a) for k, h, a in con.execute(f"select match_id, home_goals, away_goals from results where match_id in ({','.join('?' * len(part))})", part)})
for title, part in (("全部", rows), ("联赛", [r for r in rows if r["kind"] == "league"]), ("国内杯赛", [r for r in rows if r["kind"] == "cup"])):
    g = np.array([sum(real[r["id"]]) for r in part], float); print("——", title, len(part), "真的平均", round(g.mean(), 3))
    for name in ("b", "b全"):
        out = f"  {name:<4}"
        for level in ("0.01", "0.1", "1", "3", "10", "30"):
            e = np.array([r["s"][f"{name}|{level}"][3] for r in part]); slope = np.cov(e, g)[0, 1] / e.var(ddof=1)
            out += f" [{level}] 猜 {e.mean():.3f} 散 {e.std():.2f} 斜率 {slope:.2f}"
        print(out)
