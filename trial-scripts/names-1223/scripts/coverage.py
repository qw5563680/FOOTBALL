"""第 28 件：44 支队，每支队在这个赛事里的竞彩比赛有几场、几场有见证。用法：coverage.py <teams44.json> <need.json> <库> <输出 json>"""
import collections, json, sqlite3, sys
t = json.load(open(sys.argv[1], encoding="utf-8")); need = json.load(open(sys.argv[2], encoding="utf-8"))
db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[3], uri=True)
multi = set(need["multi"]) if isinstance(need["multi"], dict) else {m["jc"] for m in need["multi"]}
none = {(m["jc"] if isinstance(m, dict) else m) for m in need["none"]}
rev = collections.defaultdict(set)
for x in t: rev[(x["league"], x["project"][0]["id"])].add(x["api_team"])
print("一支项目队对上不止一个接口队号", sum(len(v) > 1 for v in rev.values()))
out = []; tot = collections.Counter()
for x in t:
    pid = x["project"][0]["id"]; wit = {w["jc"] for w in x["witness"]}
    rows = db.execute("select m.match_id, m.kickoff_utc, m.status, m.counterpart_id, r.home_goals, r.away_goals from matches m left join results r on r.match_id=m.match_id "
                      "where m.source='jc' and m.league=? and (m.home_team_id=? or m.away_team_id=?) order by m.kickoff_utc", (x["league"], pid, pid)).fetchall()
    rest = []
    for mid, ko, st, cp, hg, ag in rows:
        if mid in wit: tot["有见证"] += 1; continue
        kind = "对上不止一场" if mid in multi else "一场都对不上" if mid in none else "已经接上接口比赛" if cp else "没踢完、还没被挡" if st != "finished" else "踢完了、没有见证"
        tot[kind] += 1; rest.append({"jc": mid, "kickoff": ko, "status": st, "counterpart": cp, "kind": kind})
    alljc = db.execute("select league, count(*) from matches where source='jc' and (home_team_id=? or away_team_id=?) group by league", (pid, pid)).fetchall()
    out.append({"league": x["league"], "api_team": x["api_team"], "api_name": x["api_name"], "jc_name": list(x["jc_names"])[0], "project_id": pid,
                "jc_in_league": len(rows), "witnessed": len(wit & {r[0] for r in rows}), "rest": rest, "jc_all_leagues": dict(alljc)})
json.dump(out, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("44 支队在各自赛事里的竞彩比赛（一场算两次如果两队都在名单里）", dict(tot))
print("每一场竞彩比赛都有见证的队", sum(x["jc_in_league"] == x["witnessed"] for x in out), "/", len(out))
for x in out:
    if x["rest"]: print(x["league"], x["api_team"], x["jc_name"], "竞彩", x["jc_in_league"], "见证", x["witnessed"], [(r["jc"], r["kickoff"][:10], r["kind"]) for r in x["rest"]][:5])
