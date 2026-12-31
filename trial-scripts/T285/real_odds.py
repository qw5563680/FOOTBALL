"""拿程序自己的 read_odds、odds_scores 把赔率那几列重算一遍，和 calc.py 的比。用法：real_odds.py <数据文件夹> <games.json>"""
import json, sqlite3, sys
from collections import Counter
from pathlib import Path
from zucai.scoreboard.weekly_metrics import BUCKETS, odds_scores, read_odds
D = Path(sys.argv[1]); rows = json.load(open(D / "rows.json", encoding="utf-8")); G = {g["id"]: g for g in json.load(open(sys.argv[2], encoding="utf-8"))}
db = D / "odds.db"; db.unlink(missing_ok=True); c = sqlite3.connect(db); c.execute("create table matches(match_id text primary key, source text)"); c.execute("create table odds(match_id text, pool text, line real, selection text, price real, snapshot_utc text)")
c.executemany("insert into matches values(?,?)", [(r["match_id"], "jc") for r in rows]); want = set(G)
for m in ("2026-11", "2026-12"):
    c.executemany("insert into odds values(?,?,?,?,?,?)", [(r[1], r[2], r[3], r[4], r[5], r[6]) for r in map(json.loads, open(D / f"odds-{m}.jsonl", encoding="utf-8")) if r[1] in want])
c.commit(); q = read_odds(db, rows); diff = Counter(); show = []; new = {}
for r in rows:
    g = G[r["match_id"]]; h = (r.get("half_full_time") or {}).get("actual")
    result = dict(home_goals=r["home_goals"], away_goals=r["away_goals"], ht_home_goals=None, ht_away_goals=None)
    if h: result.update(ht_home_goals={"h": 1, "d": 0, "a": 0}[h[0]], ht_away_goals={"h": 0, "d": 0, "a": 1}[h[0]])
    s = odds_scores(q.get(r["match_id"], {}), result); out = {}
    for pool, key in (("had", "fhit"), ("crs", "o_score"), ("ttg", "o_goals"), ("hafu", "o_hf")):
        v = s.get(pool, {}).get("hit")
        if key == "o_hf" and g["hf"] is None: v = None
        out[key] = v
        if v != g.get(key): diff[key, v, g.get(key)] += 1; show.append((r["match_id"], key, v, g.get(key)))
    if "hafu" in q.get(r["match_id"], {}) and h:
        p = q[r["match_id"]]["hafu"][1]; half = {x: sum(v for k, v in p.items() if k[0] == x) for x in "hda"}; out["o_half"] = max("hda", key=half.__getitem__) == h[0]
    new[r["match_id"]] = out
print(diff); print(show[:12]); json.dump(new, open(D / "odds_hits.json", "w"))
