"""第 28 件：44 支队的见证，一场一场对原件和库。用法：check.py <teams44.json> <originals.json> <库> <数据分支目录> <输出 json>
对的是：开球同一分钟、主客同一边、常规时间比分一样、这一边的接口队号就是这支队；同一份原件里同一赛事、同一开球、同一比分的只有这一场。"""
import collections, json, sqlite3, sys
from datetime import datetime, timezone
t = json.load(open(sys.argv[1], encoding="utf-8")); org = json.load(open(sys.argv[2], encoding="utf-8"))
db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[3], uri=True); arc = sys.argv[4]
def utc(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(second=0, microsecond=0)
cache = {}
def same_in_original(path, lid, when, full):
    if path not in cache: cache[path] = json.load(open(arc + "/" + path, encoding="utf-8"))["response"]
    return [r["fixture"]["id"] for r in cache[path] if r["league"]["id"] == lid and utc(r["fixture"]["date"]) == when and [r["score"]["fulltime"]["home"], r["score"]["fulltime"]["away"]] == full]
bad = collections.Counter(); out = []
for x in t:
    pid = x["project"][0]["id"]; ws = []
    for w in x["witness"]:
        o = sorted(org[w["api"]], key=lambda r: r["path"])[-1]
        m = db.execute("select m.kickoff_utc, m.home_team_id, m.away_team_id, m.status, r.home_goals, r.away_goals from matches m left join results r on r.match_id=m.match_id where m.match_id=?", (w["jc"],)).fetchone()
        side = 0 if w["side"] == "home" else 1
        ok = {"开球同一分钟": utc(m[0]) == utc(o["date"]), "这一边是项目队": m[1 + side] == pid, "这一边是这个接口队号": str(o["home" if side == 0 else "away"][0]) == x["api_team"],
              "竞彩已踢完有比分": m[3] == "finished" and m[4] is not None, "常规时间比分一样": [m[4], m[5]] == o["fulltime"]}
        twins = same_in_original(o["path"], o["league"][0], utc(o["date"]), o["fulltime"])
        ok["原件里同开球同比分只有这一场"] = twins == [int(w["api"])]
        for k, v in ok.items():
            if not v: bad[k] += 1
        ws.append({"jc": w["jc"], "api": w["api"], "kickoff": m[0], "side": w["side"], "jc_score": [m[4], m[5]], "api_status": o["status"], "api_fulltime": o["fulltime"], "api_goals": o["goals"],
                   "api_home": o["home"], "api_away": o["away"], "api_league": o["league"], "original": o["path"], "original_sha256": o["sha256"], "opponent_kind": w["opponent_kind"],
                   "opponent_jc": w["opponent_jc"], "checks": ok, "all_ok": all(ok.values())})
    out.append({"league": x["league"], "api_team": x["api_team"], "api_name": x["api_name"], "jc_name": list(x["jc_names"])[0], "project_id": pid,
                "provisional_row": x["provisional_row"], "provisional_matches": x["provisional_matches"], "witness": ws,
                "n_ok": sum(w["all_ok"] for w in ws), "n": len(ws), "known_opponent_ok": sum(w["all_ok"] and w["opponent_kind"] != "都没有" for w in ws)})
json.dump(out, open(sys.argv[5], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("见证", sum(x["n"] for x in out), "六样都对", sum(x["n_ok"] for x in out), "不对的按样数", dict(bad))
print("队：见证全对", sum(x["n_ok"] == x["n"] for x in out), "| 至少一场全对", sum(x["n_ok"] >= 1 for x in out), "| 全对的 ≥2 场", sum(x["n_ok"] >= 2 for x in out), "| 全对且对手已认得 ≥1 场", sum(x["known_opponent_ok"] >= 1 for x in out))
for x in out:
    for w in x["witness"]:
        if not w["all_ok"]: print(" 不全对", x["league"], x["jc_name"], w["jc"], w["api"], w["jc_score"], w["api_status"], w["api_fulltime"], [k for k, v in w["checks"].items() if not v])
names = collections.Counter(w["api_league"][1] + " " + str(w["api_league"][2]) for x in out for w in x["witness"]); print(dict(names))
