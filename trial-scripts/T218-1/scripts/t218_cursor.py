# 已经问过的（进度记录里的键带赛季）：赛季和原件页上写的一不一样
import glob, json, sys
from collections import Counter
arc, sj = sys.argv[1:3]; page = json.load(open(sj)); c = Counter(); bad = Counter()
for f in glob.glob(arc + "/state/stats_backfill_cursor/apif-*.json"):
    d = json.load(open(f, encoding="utf-8"))
    for k, v in d.get("records", d).items():
        p = k.split(":")
        if len(p) < 6 or p[0] != "apif" or p[3] not in ("statistics", "events", "lineups", "players"): continue
        s = page.get("apif:" + p[4]); t = "没原件" if s is None else "一样" if s == [int(p[1]), int(p[2])] else "不一样"
        c[(p[5], t)] += 1
        if t == "不一样": bad[(p[1], p[2], tuple(s))] += 1
print(c, bad.most_common(10))
