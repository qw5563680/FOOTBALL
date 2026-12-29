"""数原件里比赛事件的种类：进球、助攻、换人、黄牌、VAR 各有多少场、多少条，按赛季分。只读本机的附件包。用法：evt.py <zip…>"""
import collections, json, sys, zipfile
fx = {}; kinds = collections.Counter(); per = collections.defaultdict(collections.Counter)
for z in sys.argv[1:]:
    with zipfile.ZipFile(z) as f:
        for n in f.namelist():
            if not n.endswith(".json") or n.endswith(".meta.json"): continue
            try: d = json.loads(f.read(n))
            except Exception: continue
            for r in d.get("response") or []:
                if not isinstance(r, dict) or "events" not in r or "fixture" not in r: continue
                if (r["fixture"].get("status") or {}).get("short") not in ("FT", "AET", "PEN"): continue
                fx[r["fixture"]["id"]] = r
for r in fx.values():
    s = r["league"]["season"]; e = r["events"] or []; per[s]["场"] += 1
    if not e: per[s]["没事件"] += 1; continue
    g = [x for x in e if x["type"] == "Goal" and x["detail"] in ("Normal Goal",)]; per[s]["运动战等进球"] += len(g); per[s]["写了助攻"] += sum(1 for x in g if (x.get("assist") or {}).get("id"))
    v = [x for x in e if x["type"] == "Var"]; per[s]["有VAR的场"] += bool(v); per[s]["VAR条"] += len(v)
    for x in v: kinds[x["detail"]] += 1
for s in sorted(per): print(s, dict(per[s]))
print(kinds.most_common(12))
