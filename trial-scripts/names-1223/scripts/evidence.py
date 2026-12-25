"""第 28 件：要新备队名证据的队，一支一行。用法：evidence.py <need.json> <pair.json> <库> <输出 json>
只读。一支队 = （赛事，接口队号）。见证 = 正好对上一场竞彩比赛的那些场（need.json 的 uniq）。"""
import collections, json, sqlite3, sys
need = json.load(open(sys.argv[1], encoding="utf-8")); pair = {str(p["id"]): p for p in json.load(open(sys.argv[2], encoding="utf-8"))}
db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[3], uri=True)
def team(tid):
    r = db.execute("select id, name, aliases from teams where id=?", (tid,)).fetchone()
    return None if r is None else {"id": r[0], "name": r[1], "aliases": json.loads(r[2] or "[]")}
teams = {}
for u in need["uniq"]:
    p = pair[str(u["api"])]; m = db.execute("select home_team_id, away_team_id, league, kickoff_utc, status from matches where match_id=?", (u["jc"],)).fetchone()
    assert m is not None, u["jc"]
    for i, side in enumerate(("home", "away")):
        if u["kinds"][i] != "都没有": continue
        s = p["sides"][i]; jt = team(m[i]); other = 1 - i
        key = (u["league"], str(s["id"]))
        t = teams.setdefault(key, {"league": u["league"], "api_team": str(s["id"]), "api_name": s["name"], "jc_names": collections.Counter(), "project": collections.Counter(), "witness": []})
        t["jc_names"][u["jc_home"] if i == 0 else u["jc_away"]] += 1
        t["project"][(jt["id"], jt["name"]) if jt else (None, None)] += 1
        t["witness"].append({"jc": u["jc"], "api": str(u["api"]), "kickoff": u["kickoff"], "side": side, "status": u["status"], "score": u["score"],
                             "opponent_kind": u["kinds"][other], "opponent_api": p["sides"][other]["name"], "opponent_jc": u["jc_away"] if i == 0 else u["jc_home"]})
out = []
for key, t in sorted(teams.items()):
    prov = db.execute("select id, name from teams where name=?", ("apif:team:" + t["api_team"],)).fetchone()
    n_prov = 0; by_league = {}
    if prov:
        for lg, n in db.execute("select league, count(*) from matches where home_team_id=? or away_team_id=? group by league", (prov[0], prov[0])): by_league[lg] = n; n_prov += n
    pj = [{"id": k[0], "name": k[1], "n": v} for k, v in t["project"].items()]
    played = [w for w in t["witness"] if w["status"] in ("FT", "AET", "PEN")]
    out.append({"league": t["league"], "api_team": t["api_team"], "api_name": t["api_name"], "jc_names": dict(t["jc_names"]), "project": pj,
                "provisional_row": prov[0] if prov else None, "provisional_matches": by_league, "witness": t["witness"],
                "n_witness": len(t["witness"]), "n_played": len(played), "strong": sum(1 for w in played if w["opponent_kind"] != "都没有")})
json.dump(out, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("队", len(out), "见证", sum(x["n_witness"] for x in out), "场次", len({w["api"] for x in out for w in x["witness"]}))
print("按赛事", dict(collections.Counter(x["league"] for x in out)))
print("竞彩名不止一个", sum(len(x["jc_names"]) > 1 for x in out), "项目队不止一个", sum(len(x["project"]) > 1 for x in out), "有临时身份行", sum(x["provisional_row"] is not None for x in out))
print("见证都还没踢", sum(x["n_played"] == 0 for x in out), "踢完的见证里对手已认得", sum(x["strong"] > 0 for x in out), "见证 ≥2 场", sum(x["n_witness"] >= 2 for x in out))
