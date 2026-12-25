"""第 28 件：对上不止一场的竞彩比赛逐场看。用法：multi.py <need_v2.json> <pair_v2.json> <recheck_full.json> <checked.json> <elsewhere.json> <库> <输出 json>
候选 = 同开球、常规时间比分一样（用原件里现在的比分）的被挡接口比赛。排除 = 候选的某一边已经确定是另一支队
（已有对照指向别的名字，或者这一批里它凭自己的见证对上了别的竞彩队名）。"""
import json, sqlite3, sys
from datetime import datetime, timezone
need = json.load(open(sys.argv[1], encoding="utf-8")); pair = json.load(open(sys.argv[2], encoding="utf-8")); rc = json.load(open(sys.argv[3], encoding="utf-8"))
chk = json.load(open(sys.argv[4], encoding="utf-8")); els = json.load(open(sys.argv[5], encoding="utf-8")); db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[6], uri=True)
now = {d["id"]: d for d in rc["diff"]}
batch = {(x["league"], x["api_team"]): x["jc_name"] for x in chk if x["n_ok"] >= 1}
def utc(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(second=0, microsecond=0)
out = []
for mid in need["multi"]:
    m = db.execute("select m.league, m.kickoff_utc, h.name, a.name, r.home_goals, r.away_goals, m.counterpart_id, m.status from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id left join results r on r.match_id=m.match_id where m.match_id=?", (mid,)).fetchone()
    cands = []
    for p in pair:
        if mid not in [c[0] for c in p["cands"]]: continue
        full = now[p["id"]]["fulltime"] if p["id"] in now else p["score"]
        if utc(p["kickoff"]) != utc(m[1]) or full != [m[4], m[5]]: continue
        why = []
        for i, s in enumerate(p["sides"]):
            jcname = m[2 + i]; known = s["canonical"] if s["bound"] else batch.get((p["league"], s["id"]))
            if known and known != jcname: why.append(f"{s['name']} 已确定是「{known}」，不是「{jcname}」")
        cands.append({"api": p["id"], "home": p["sides"][0]["name"], "away": p["sides"][1]["name"], "fulltime": full, "out": why,
                      "sides": [{"id": s["id"], "name": s["name"], "bound": s["bound"], "canonical": s["canonical"], "t209": bool(s["t209"]), "elsewhere": bool(els.get(f"{p['league']}:{s['id']}", {}).get("alias")), "in_batch": batch.get((p["league"], s["id"]))} for s in p["sides"]]})
    left = [c for c in cands if not c["out"]]
    out.append({"jc": mid, "league": m[0], "kickoff": m[1], "home": m[2], "away": m[3], "score": [m[4], m[5]], "linked": m[6], "cands": cands, "left": [c["api"] for c in left]})
    print(mid, m[0], m[1][:10], m[2], f"{m[4]}:{m[5]}", m[3], "| 已接上:", m[6], "| 候选", len(cands), "→ 排除后剩", len(left))
    for c in cands:
        tag = "剩" if not c["out"] else "排除"
        print("   ", tag, c["api"], c["home"], "对", c["away"], c["fulltime"], "；".join(c["out"]), "" if c["out"] else [("已有对照" if s["bound"] else "本批" if s["in_batch"] else "试算名单" if s["t209"] else "别的赛事有对照" if s["elsewhere"] else "要新证据") for s in c["sides"]])
json.dump(out, open(sys.argv[7], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
