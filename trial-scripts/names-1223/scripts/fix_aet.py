"""第 28 件更正：加时赛要拿常规时间（90 分钟）的比分和竞彩比。用法：fix_aet.py <pair.json> <need.json> <originals.json> <库> <pair_v2.json> <need_v2.json>
只改状态是 AET 的被挡比赛：比分换成原件里的常规时间比分，重算「同开球同比分」，再把竞彩那一场从「一场都对不上」挪到「正好一场」。"""
import json, sqlite3, sys
from datetime import datetime, timezone
pair = json.load(open(sys.argv[1], encoding="utf-8")); need = json.load(open(sys.argv[2], encoding="utf-8")); org = json.load(open(sys.argv[3], encoding="utf-8"))
db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[4], uri=True)
def utc(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(second=0, microsecond=0)
changed = []
for p in pair:
    if p["status"] != "AET": continue
    o = sorted(org[str(p["id"])], key=lambda r: r["path"])[-1]; full = o["fulltime"]
    same = []
    for c in p["cands"]:
        r = db.execute("select home_goals, away_goals from results where match_id=?", (c[0],)).fetchone()
        if r is not None and utc(c[1]) == utc(p["kickoff"]) and [r[0], r[1]] == full: same.append(c[0])
    changed.append((p["id"], p["score"], full, p["same"], same)); p["score_final"] = p["score"]; p["score"] = full; p["same"] = same
print("改了", changed)
for fid, old, full, was, now in changed:
    p = next(x for x in pair if x["id"] == fid)
    if len(now) == 1 and now[0] in need["none"]:
        # 这一场竞彩比赛别的被挡比赛里还有没有同开球同比分的
        others = [x["id"] for x in pair if x["id"] != fid and now[0] in x["same"]]
        assert not others, others
        info = db.execute("select h.name, a.name from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id where m.match_id=?", (now[0],)).fetchone()
        need["none"].remove(now[0])
        need["uniq"].append({"jc": now[0], "league": p["league"], "kickoff": p["kickoff"], "status": p["status"], "score": full, "jc_home": info[0], "jc_away": info[1], "api": fid,
                             "api_home": p["sides"][0]["name"], "api_away": p["sides"][1]["name"], "kinds": ["都没有" if not s["bound"] and not s["t209"] else "已有对照" if s["bound"] else "试算名单里" for s in p["sides"]],
                             "canon": [s["canonical"] for s in p["sides"]]})
json.dump(pair, open(sys.argv[5], "w", encoding="utf-8"), ensure_ascii=False); json.dump(need, open(sys.argv[6], "w", encoding="utf-8"), ensure_ascii=False)
like = [x for x in pair if len(x["same"]) == 1]
print("被挡", len(pair), "同开球同比分正好一场竞彩", len(like), "其中还没踢", sum(x["status"] == "NS" for x in like), "| 竞彩比赛：正好一场", len(need["uniq"]), "不止一场", len(need["multi"]), "对不上", len(need["none"]))
