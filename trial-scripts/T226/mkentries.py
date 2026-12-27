# 只读：照 T226 草稿的样子，把「确实是判的」35 场排成清单条目的草稿（批准三项先空着，所有者批了再填）。
# 用法：mkentries.py <库> <agent_out.json> <named.json> <mkcomment.py 里的中文原因> <输出 json>
import json, re, sqlite3, sys
c = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[1], uri=True)
j = json.load(open(sys.argv[2], encoding="utf-8")); n = json.load(open(sys.argv[3], encoding="utf-8"))
src = open(sys.argv[4], encoding="utf-8").read(); m = re.search(r"R = (\{.*?\n \d+: [^\n]*\})\n", src, re.S); R = eval(m.group(1)); assert len(R) == 50
name = dict(c.execute("select id, name from teams")); out = []
for o in j:
    if o["verdict"] != "awarded": continue
    r = n[o["no"] - 1]; mid = r["match_id"]
    row = c.execute("select league, kickoff_utc, home_team_id, away_team_id, status from matches where match_id=?", (mid,)).fetchone()
    res = c.execute("select home_goals, away_goals, ht_home_goals from results where match_id=?", (mid,)).fetchone()
    assert row and res and row[4] == "finished" and "%d:%d" % res[:2] == r["score"] and res[2] is None, (o["no"], row, res)
    out.append({"match_id": mid, "league": row[0], "kickoff_utc": row[1], "home": name[row[2]], "away": name[row[3]], "home_goals": res[0], "away_goals": res[1],
                "ruling": R[o["no"]], "evidence": [s["url"] for s in o["sources"]], "approved_by": None, "approved_utc": None, "approval_pr": None,
                "_no": o["no"], "_pitch_score": o.get("pitch_score")})
json.dump({"schema_version": 1, "matches": out}, open(sys.argv[5], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(out), "条；库里都是「已结束」、比分和清单一样、没有半场比分；来源", sorted({x["match_id"].split(":")[0] for x in out}), "；重复", len(out) - len({x["match_id"] for x in out}))
