"""908 页原件 → 241 个国内赛事踢完的比赛，九十分钟比分。每行 [编号, 赛事号, 开球, 主队号, 客队号, 主进球, 客进球]。用法：rows241.py <出口> <zip…>"""
import json, sys, zipfile
from collections import Counter
seen, bad = {}, Counter()
for p in sys.argv[2:]:
    z = zipfile.ZipFile(p)
    for i in z.namelist():
        if i.endswith(".meta.json"): continue
        for x in json.loads(z.read(i))["response"]:
            f, l, t = x["fixture"], x["league"], x["teams"]; s = f["status"]["short"]
            if s not in ("FT", "AET", "PEN"): bad[s] += 1; continue
            g = x["score"]["fulltime"]; h, a = (g["home"], g["away"]) if g["home"] is not None and g["away"] is not None else ((x["goals"]["home"], x["goals"]["away"]) if s == "FT" else (None, None))
            if h is None or a is None: bad["没有九十分钟比分"] += 1; continue
            seen[f["id"]] = [f["id"], l["id"], f["date"], t["home"]["id"], t["away"]["id"], h, a]
json.dump(list(seen.values()), open(sys.argv[1], "w")); print(len(seen), dict(bad), "赛事", len({r[1] for r in seen.values()}), "2025-08 以前", sum(r[2] < "2025-08" for r in seen.values()))
