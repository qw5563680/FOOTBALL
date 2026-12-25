"""第 28 件加一条：法国杯／80＝里昂。见证和南锡那条是同一场（apif 1653659 ＝ jc:2043584），只是换成主队这一边。
用法：mk_lyon.py <draft45.json> <feeds.db> <主干 api_football.json> <out.json>"""
import copy, hashlib, json, sqlite3, sys
d45 = json.load(open(sys.argv[1], encoding="utf-8"))
db = sqlite3.connect("file:" + sys.argv[2] + "?mode=ro&immutable=1", uri=True)
main = json.load(open(sys.argv[3], encoding="utf-8"))
nancy = d45["法国杯"]["102"]; w0 = nancy["evidence"][0]["witnesses"][0]
name = dict(db.execute("select id, name from teams")); rid = {v: k for k, v in name.items()}
assert name[int(nancy["evidence"][0]["project_team_id"])] == "南锡", name[int(nancy["evidence"][0]["project_team_id"])]
assert name[int(nancy["evidence"][0]["provisional_team_row_id"])] == "apif:team:102"
assert w0["apif_home"] == [80, "Lyon"] and w0["counterpart_id"] == "jc:2043584"
src = main["法甲"]["80"]; assert src["canonical"] == "里昂" and src["status"] == "auto_verified", src
assert "80" not in main.get("法国杯", {})
row = list(db.execute("select m.league, m.kickoff_utc, h.name, a.name from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id where m.match_id='jc:2043584'"))
assert row == [("法国杯", "2026-12-20T13:45:00.000000Z", "里昂", "南锡")], row
ev = copy.deepcopy(nancy["evidence"][0])
ev["project_team_id"] = str(rid["里昂"]); ev["provisional_team_row_id"] = str(rid["apif:team:80"])
w = copy.deepcopy(w0); w["side"] = "home"; w["opponent"] = "本批条目（法国杯／102 南锡）"; w["opponent_jc_name"] = "南锡"
ev["witnesses"] = [w]
ev["note"] = ev["note"] + " 同一个接口队号 80 在法甲已有生效条目（里昂，auto_verified）。"
entry = dict(binding_scope={"category": "club/men/senior/first", "leagues": ["法国杯"]}, canonical="里昂", evidence=[ev], name="Lyon", status="proposed")
out = {"法国杯": {"80": entry}}
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(sys.argv[4], "w", encoding="utf-8").write(text)
print("里昂 正式行", rid["里昂"], "临时行", rid["apif:team:80"], "；条目字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest())
print(json.dumps(w, ensure_ascii=False)[:700])
