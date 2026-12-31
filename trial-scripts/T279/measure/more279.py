"""再看三样：别的俱乐部里动得多的都是什么；国家队报得有把握的那些准不准；举例的队名。用法：more279.py <real279.pkl> <table.npz> <库> <rows616.jsonl>"""
import collections, json, pickle, sqlite3, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); info, I = Z["info"], Z["inner"]; T = np.load(sys.argv[2]); con = sqlite3.connect(f"file:{sys.argv[3]}?mode=ro&immutable=1", uri=True)
nat = np.array([i[2] for i in info]); near = np.array([i[4] for i in info]); top = 100 * np.abs(I["都学"][:, 3:6] - I["都不学"][:, 3:6]).max(1)
name = dict(con.execute("select id,name from teams")); team = {i[0]: con.execute("select home_team_id,away_team_id from matches where match_id=?", (i[0],)).fetchone() for n, i in enumerate(info) if top[n] > 2}
m = ~nat & (near == 0) & (top > 2); print("别的俱乐部动 2 个点以上的", collections.Counter(info[i][1] for i in np.flatnonzero(m)), "；两边都是临时身份的", sum(all(name[t].startswith("apif:") for t in team[info[i][0]]) for i in np.flatnonzero(m)), "；一边是的", sum(any(name[t].startswith("apif:") for t in team[info[i][0]]) for i in np.flatnonzero(m)))
rest = ~nat & (near == 0) & (top <= 2); print("别的俱乐部里剩下的", int(rest.sum()), "场，平均动", round(top[rest].mean(), 3)); w = ~nat & (near == 0) & np.array([i[1] != "俱世界杯" for i in info]); print("不算俱世界杯的", int(w.sum()), "场，平均动", round(top[w].mean(), 3), "最多", round(top[w].max(), 2))
ids = T["match"].astype(str); key = {i[0]: n for n, i in enumerate(info)}; ix = np.array([key[ids[i]] for i in Z["order"]]); n2 = nat[ix]
goals = {i[0]: con.execute("select home_goals,away_goals from results where match_id=?", (i[0],)).fetchone() for i in info if i[2]}
def calib(P, who, idx):
    for lo, hi in ((.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)):
        rows = [(max(p[3], p[5]), (g[0] > g[1]) if p[3] >= p[5] else (g[1] > g[0])) for p, j in zip(P, idx) if nat[j] for g in [goals[info[j][0]]]]; pick = [(a, b) for a, b in rows if lo <= a < hi]
        if pick: print("  ", who, f"看好的一方 {lo:.0%} 到 {min(hi, 1):.0%}", len(pick), "场，平均报", round(100 * np.mean([a for a, _ in pick]), 1), "，真赢", round(100 * np.mean([b for _, b in pick]), 1))
for way in ("都不学", "都学"):
    print("== 里层", way); calib(I[way], way, range(len(info)))
    for c in ("乙", "甲"): print("== 最后出来的", c, way); calib(Z["outer"][c, way], way, ix)
names = {}
for line in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(line); names[r[7]] = r[8]; names[r[9]] = r[10]
print({k: names.get(k) for k in (5533, 8150, 5536, 5531, 5527, 5541, 8168, 10984, 1543, 8167, 8169, 5159, 10982, 1521, 1535, 1144, 794, 3261, 21310, 25369, 3048, 1303, 22039, 2827, 2356, 2350)})
