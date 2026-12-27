"""扫数据分支上存着的接口赛程原件（state/catalogue/*/backfill/api-football/*/fixtures_*.json），数每场比赛的状态；
同一场有几份的，取文件路径排在最后的那一份。把「判的结果」（AWD、WO）和中止（ABD）等列出来。只读。
用法：scan_status.py <数据分支目录> <输出 json>"""
import collections, glob, json, sys
arc, out = sys.argv[1:3]
files = sorted(glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json"), key=lambda p: (p.split("/")[-2], p.split("/")[-1]))
best = {}; params = collections.Counter(); bad = 0
for p in files:
    try: d = json.load(open(p, encoding="utf-8"))
    except Exception: bad += 1; continue
    par = d.get("parameters") or {}
    params[tuple(sorted(par.keys())) if isinstance(par, dict) else "?"] += 1
    for r in d.get("response") or []:
        f = r.get("fixture") or {}; lg = r.get("league") or {}; t = r.get("teams") or {}; g = r.get("goals") or {}; sc = r.get("score") or {}
        best[f.get("id")] = dict(id=f.get("id"), date=f.get("date"), st=(f.get("status") or {}).get("short"), long=(f.get("status") or {}).get("long"),
            lid=lg.get("id"), lname=lg.get("name"), country=lg.get("country"), season=lg.get("season"), round=lg.get("round"),
            h=(t.get("home") or {}).get("name"), a=(t.get("away") or {}).get("name"), hid=(t.get("home") or {}).get("id"), aid=(t.get("away") or {}).get("id"),
            hw=(t.get("home") or {}).get("winner"), aw=(t.get("away") or {}).get("winner"),
            g=[g.get("home"), g.get("away")], ht=[(sc.get("halftime") or {}).get("home"), (sc.get("halftime") or {}).get("away")], src=p[len(arc) + 1:])
print("文件", len(files), "读不了", bad, "比赛", len(best)); print("参数", params.most_common(5))
st = collections.Counter(x["st"] for x in best.values()); print("状态", st.most_common())
json.dump([x for x in best.values() if x["st"] not in ("FT", "NS", "AET", "PEN", "TBD")], open(out, "w", encoding="utf-8"), ensure_ascii=False)
json.dump(dict(st), open(out + ".status.json", "w", encoding="utf-8"), ensure_ascii=False)
ls = collections.Counter((x["lid"], x["lname"], x["country"]) for x in best.values()); print("赛事数", len(ls))
print("ok")
