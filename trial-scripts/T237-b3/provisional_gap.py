"""数一数：接口来的、已有赛果的比赛里，有一边球队还是临时身份（队名以 apif:team: 开头）的有多少，按赛事分。只读。
这类比赛在「要真实采集时间」的赛事里不进训练（pooled.py source_eligible_history）。
用法：provisional_gap.py <库> <apif_history_training.json>"""
import collections, json, sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
pol = json.load(open(sys.argv[2], encoding="utf-8"))
ent = pol.get("leagues") or pol.get("sources") or pol
if isinstance(ent, list):
    actual = {e.get("league") for e in ent if e.get("availability_policy") == "actual_capture"}; allp = {e.get("league") for e in ent}
else:
    actual = {k for k, v in ent.items() if isinstance(v, dict) and v.get("availability_policy") == "actual_capture"}; allp = set(ent)
print("政策文件里的赛事", len(allp), "其中要真实采集时间的", len(actual))
rows = db.execute("""select m.match_id, m.league, substr(m.kickoff_utc,1,4), h.name, a.name
                     from matches m join results r on r.match_id = m.match_id
                     join teams h on h.id = m.home_team_id join teams a on a.id = m.away_team_id
                     where m.source = 'apif' and m.status = 'finished'""").fetchall()
tot = collections.Counter(); bad = collections.Counter(); badteams = collections.defaultdict(set)
for mid, lg, yr, h, a in rows:
    tot[lg] += 1
    p = [n for n in (h, a) if n.startswith("apif:team:")]
    if p:
        bad[lg] += 1; badteams[lg].update(p)
T = sum(tot.values()); B = sum(bad.values())
print("接口来的有赛果的比赛", T, "；有一边是临时身份的", B)
ta = sum(v for k, v in tot.items() if k in actual); ba = sum(v for k, v in bad.items() if k in actual)
print("其中在要真实采集时间的赛事里：比赛", ta, "；有一边是临时身份的", ba)
print("按赛事（只列要真实采集时间的；赛事 临时身份的比赛／全部比赛 临时身份球队数）：")
for lg, n in sorted(((k, v) for k, v in bad.items() if k in actual), key=lambda x: -x[1])[:45]:
    print(" ", lg, f"{n}／{tot[lg]}", len(badteams[lg]))
fin = [t for t in badteams.get("芬超", ())]
print("芬超的临时身份：", sorted(fin))
print("不在要真实采集时间的赛事里、但有临时身份的比赛：", B - ba, [(k, v) for k, v in bad.most_common() if k not in actual][:12])
