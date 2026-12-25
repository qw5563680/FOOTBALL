"""第 28 件：对上不止一场的 6 场竞彩比赛，逐场看过以后定下是哪一场接口比赛，加进见证（标明是靠排除或前后一致定的，不算严的见证）。
用法：fix_multi.py <need_v2.json> <pair_v2.json> <recheck_full.json> <库> <need_v3.json> <pair_v3.json>"""
import json, sqlite3, sys
need = json.load(open(sys.argv[1], encoding="utf-8")); pair = json.load(open(sys.argv[2], encoding="utf-8")); rc = {d["id"]: d for d in json.load(open(sys.argv[3], encoding="utf-8"))["diff"]}
db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[4], uri=True)
PICK = {"jc:2042684": ("1588846", "同开球同比分的另一场是 Grimsby 对 Nottingham Forest U21；Grimsby 凭自己的见证是「格里姆」，不是「伯顿」"),
        "jc:2041643": ("1588908", "同开球同比分的另一场是 Crewe 对 Aston Villa U21；「米尔顿」在 jc:2042685 里是客队，两场都出现的接口球队只有 Milton Keynes Dons"),
        "jc:2042685": ("1588906", "同开球同比分的另一场是 Crawley Town 对 Brentford U21；「米尔顿」在 jc:2041643 里是主队，两场都出现的接口球队只有 Milton Keynes Dons"),
        "jc:2043584": ("1653659", "被挡的时候还没踢，同开球的有 5 场；踢完以后比分一样的只有这一场（2:2，点球决胜）"),
        "jc:2041517": ("1630359", "同开球同比分的另一场是 Phnom Penh Crown 对 Kuching FA；上海申花、淡宾尼士各自另有严的见证"),
        "jc:2042518": ("1630401", "同开球同比分的另一场是 Kitchee 对 Phnom Penh Crown；上海申花另有严的见证")}
by = {p["id"]: p for p in pair}
for mid, (fid, why) in PICK.items():
    assert mid in need["multi"], mid
    p = by[fid]
    if fid in rc: p["status"] = rc[fid]["status_original"]; p["score"] = rc[fid]["fulltime"]
    info = db.execute("select h.name, a.name, r.home_goals, r.away_goals from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id join results r on r.match_id=m.match_id where m.match_id=?", (mid,)).fetchone()
    assert [info[2], info[3]] == p["score"], (mid, info, p["score"])
    need["uniq"].append({"jc": mid, "league": p["league"], "kickoff": p["kickoff"], "status": p["status"], "score": p["score"], "jc_home": info[0], "jc_away": info[1], "api": fid,
                         "api_home": p["sides"][0]["name"], "api_away": p["sides"][1]["name"], "kinds": ["已有对照" if s["bound"] else "试算名单里" if s["t209"] else "都没有" for s in p["sides"]],
                         "canon": [s["canonical"] for s in p["sides"]], "picked": why})
    del need["multi"][mid]
json.dump(need, open(sys.argv[5], "w", encoding="utf-8"), ensure_ascii=False); json.dump(pair, open(sys.argv[6], "w", encoding="utf-8"), ensure_ascii=False)
print("竞彩比赛：定下一场的", len(need["uniq"]), "其中逐场看定的", sum("picked" in u for u in need["uniq"]), "| 还不止一场", list(need["multi"]), "| 对不上", need["none"])
