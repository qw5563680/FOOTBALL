"""5 支英甲撞车的队：库里英甲有几场挂在临时身份下；竞彩卖过的英甲里，有没有和接口行同一分钟、主客同边、比分一样的见证。只读。
用法：l1wit.py <feeds.db> <out.json>"""
import collections, json, sqlite3, sys
db = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro&immutable=1", uri=True)
T = {"74": "谢周三", "1348": "米尔顿", "1349": "奥德汉姆", "1356": "布莱克浦", "1376": "诺茨郡", "80": "里昂"}
name = dict(db.execute("select id, name from teams"))
rid = {v: k for k, v in name.items()}
res = dict(db.execute("select match_id, home_goals || ':' || away_goals from results"))
out = {}
for pid, cn in T.items():
    prov = rid.get("apif:team:" + pid); canon = rid.get(cn)
    row = dict(pid=pid, canonical=cn, provisional_row=prov, canonical_row=canon)
    by = collections.Counter(); jcby = collections.Counter()
    games = []
    for t, tag in ((prov, "临时"), (canon, "正式")):
        if t is None:
            continue
        for mid, src, lg, h, a, ko, st in db.execute("select match_id, source, league, home_team_id, away_team_id, kickoff_utc, status from matches where home_team_id=? or away_team_id=?", (t, t)):
            games.append((tag, mid, src, lg, h, a, ko, st))
            (by if tag == "临时" else jcby)[(lg, src)] += 1
    row["临时身份下"] = {f"{k[0]}/{k[1]}": v for k, v in sorted(by.items())}
    row["正式身份下"] = {f"{k[0]}/{k[1]}": v for k, v in sorted(jcby.items())}
    lg_want = "法国杯" if pid == "80" else "英甲"
    wit = []
    P = [g for g in games if g[0] == "临时" and g[3] == lg_want]
    C = [g for g in games if g[0] == "正式" and g[3] == lg_want]
    for c in C:
        for p in P:
            if c[6][:16] == p[6][:16] and ((c[4] == canon) == (p[4] == prov)):
                wit.append(dict(jc=c[1], apif=p[1], kickoff=c[6], side="home" if c[4] == canon else "away", jc_score=res.get(c[1]), apif_score=res.get(p[1]), apif_status=p[7],
                                jc_pair=[name[c[4]], name[c[5]]], apif_pair=[name[p[4]], name[p[5]]]))
    row["本赛事见证"] = wit
    out[pid] = row
    print(cn, pid, "临时行", prov, "正式行", canon)
    print("  临时身份下", row["临时身份下"]); print("  正式身份下", row["正式身份下"]); print("  本赛事（%s）见证" % lg_want, len(wit))
    for w in wit[:4]:
        print("    ", w)
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
