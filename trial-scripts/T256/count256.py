"""T256 现状一节的数，全从数据分支的存档文件数。只读、不联网。
用法：python3 -I count256.py <放 matches.jsonl、teams.jsonl、apif_fixture_index.jsonl、stats_coverage.json、feed_manifest.json 的目录>
一场比赛＝同一联赛、两队相同、开球相差不超过 3 小时的几行只算一场；主客写反的也并。"""
import json, sys, datetime as D
from collections import Counter, defaultdict
d = sys.argv[1]; LG = ("英冠", "法乙", "巴甲")
C = json.load(open(d + "/feed_manifest.json", encoding="utf-8"))["columns"]["matches"]
rows = [dict(zip(C, json.loads(l))) for l in open(d + "/matches.jsonl", encoding="utf-8")]
print("全库比赛行", len(rows))
def when(r): return D.datetime.fromisoformat(r["kickoff_utc"].replace("Z", "+00:00"))
def season(r):
    t = when(r); return t.year if r["league"] == "巴甲" else t.year - (t.month < 7)
prio = {"jc": 0, "fd": 1, "fdorg": 2, "c500": 3, "apif": 4}
for lg in LG:
    games = defaultdict(list)
    for r in rows:
        if r["league"] == lg and r["status"] != "cancelled": games[frozenset((r["home_team_id"], r["away_team_id"]))].append(r)
    uniq = []
    for g in games.values():
        g.sort(key=when); cur = [g[0]]
        for r in g[1:]:
            if when(r) - when(cur[0]) <= D.timedelta(hours=3): cur.append(r)
            else: uniq.append(cur); cur = [r]
        uniq.append(cur)
    fin = [u for u in uniq if any(r["status"] == "finished" for r in u)]; left = [u for u in uniq if all(r["status"] != "finished" for r in u)]
    c = Counter(season(u[0]) for u in fin); since = {k: v for k, v in sorted(c.items()) if k >= 2023}
    print(lg, "踢完（不重复）", dict(sorted(c.items())), "2023 起", sum(since.values()), "没踢", len(left), "行数", Counter(r["source"] for r in rows if r["league"] == lg and season(r) == 2026))
    print("   竞彩 9 月起", sum(1 for r in rows if r["league"] == lg and r["source"] == "jc" and r["kickoff_utc"] >= "2026-08-31T16:00"))
jc = Counter(r["league"] for r in rows if r["source"] == "jc" and r["kickoff_utc"] >= "2026-08-31T16:00")
print("竞彩 9 月起一共", sum(jc.values()), "场", len(jc), "个赛事；名次", [(lg, [k for k, _ in jc.most_common()].index(lg) + 1) for lg in LG])
idx = Counter(json.loads(l)[4] for l in open(d + "/apif_fixture_index.jsonl", encoding="utf-8")); print("接口索引", sum(idx.values()), "行；三个联赛", {lg: idx.get(lg, 0) for lg in LG})
cov = json.load(open(d + "/stats_coverage.json", encoding="utf-8"))["rows"]
for lg in LG: print(lg, "技术数据清单里的端点", Counter(r["endpoint"] for r in cov if r["league"] == lg))
