"""已经接好的七个桥接联赛：踢完的场里有多少场连上了接口编号，给 T256 定合格线用。只读。"""
import json, sys, datetime as D
from collections import defaultdict
d = sys.argv[1]
C = json.load(open(d + "/feed_manifest.json", encoding="utf-8"))["columns"]["matches"]
rows = [dict(zip(C, json.loads(l))) for l in open(d + "/matches.jsonl", encoding="utf-8")]
linked = {json.loads(l)[3] for l in open(d + "/apif_fixture_index.jsonl", encoding="utf-8")}
def when(r): return D.datetime.fromisoformat(r["kickoff_utc"].replace("Z", "+00:00"))
for lg in ("英超", "西甲", "意甲", "德甲", "法甲", "荷甲", "葡超"):
    games = defaultdict(list)
    for r in rows:
        if r["league"] == lg and r["status"] != "cancelled": games[(r["home_team_id"], r["away_team_id"])].append(r)
    out = defaultdict(lambda: [0, 0]); miss = []
    for g in games.values():
        g.sort(key=when); groups = [[g[0]]]
        for r in g[1:]:
            (groups[-1].append(r) if when(r) - when(groups[-1][0]) <= D.timedelta(hours=3) else groups.append([r]))
        for u in groups:
            if not any(r["status"] == "finished" for r in u): continue
            t = when(u[0]); s = t.year - (t.month < 7); out[s][0] += 1; ok = any(r["match_id"] in linked or r["source"] == "apif" for r in u); out[s][1] += ok
            if not ok and s >= 2023: miss.append(u[0]["match_id"])
    print(lg, {k: tuple(v) for k, v in sorted(out.items()) if k >= 2022}, "2023 起没连上", len(miss), miss[:6])
