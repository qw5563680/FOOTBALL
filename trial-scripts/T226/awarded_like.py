"""库里「像是判出来的比分」的比赛：全场 3:0 或 0:3、没有半场比分，而同一赛事同一年别的比赛大多有半场比分。只读。
用法：awarded_like.py <库> <输出 json> [同赛事同年有半场比分的比例下限，默认 0.9]"""
import collections, json, sqlite3, sys
dbp, out = sys.argv[1:3]; floor = float(sys.argv[3]) if len(sys.argv) > 3 else 0.9
db = sqlite3.connect(f"file:{dbp}?mode=ro&immutable=1", uri=True)
rows = db.execute("""select m.match_id, m.source, m.league, m.kickoff_utc, m.status, m.home_team_id, m.away_team_id, r.home_goals, r.away_goals, r.ht_home_goals, r.available_source
                     from matches m join results r on r.match_id = m.match_id""").fetchall()
names = dict(db.execute("select id, name from teams"))
tot = collections.Counter(); ht = collections.Counter()
for mid, src, lg, ko, st, h, a, hg, ag, hh, av in rows:
    k = (src, lg, ko[:4]); tot[k] += 1; ht[k] += hh is not None
res = []
for mid, src, lg, ko, st, h, a, hg, ag, hh, av in rows:
    k = (src, lg, ko[:4])
    if hh is None and (hg, ag) in ((3, 0), (0, 3)) and tot[k] >= 20 and ht[k] / tot[k] >= floor:
        res.append(dict(match_id=mid, source=src, league=lg, kickoff=ko, status=st, home=names.get(h), away=names.get(a), score=[hg, ag], share=round(ht[k] / tot[k], 3), n=tot[k], result_source=av))
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
print("有赛果的比赛", len(rows), "像判出来的", len(res))
print(collections.Counter((x["league"], x["kickoff"][:4]) for x in res).most_common(40))
print(collections.Counter(x["source"] for x in res).most_common())
print("ok")
