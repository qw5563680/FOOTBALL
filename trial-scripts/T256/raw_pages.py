"""逐个打开每天那几班存下的原件包，只留 fixtures?date= 页里英冠、法乙、巴甲的比赛。用法：python3 -I raw_pages.py <包.zip> <输出.jsonl>（追加）"""
import json, sys, zipfile, hashlib
z = zipfile.ZipFile(sys.argv[1]); out = open(sys.argv[2], "a", encoding="utf-8"); n = p = 0
for name in z.namelist():
    if not name.startswith("api-football/") or not name.endswith(".json") or name.endswith(".meta.json"): continue
    raw = z.read(name)
    try: d = json.loads(raw)
    except ValueError: continue
    if not isinstance(d, dict) or d.get("get") != "fixtures" or set(d.get("parameters") or {}) - {"date", "page"}: continue
    meta = json.loads(z.read(name + ".meta.json")); p += 1
    for g in d["response"]:
        if g["league"]["id"] in (40, 62, 71):
            n += 1
            out.write(json.dumps(dict(cap=meta["fetched_at_utc"], sha=hashlib.sha256(raw).hexdigest(), day=d["parameters"]["date"], id=g["fixture"]["id"], when=g["fixture"]["timestamp"], st=g["fixture"]["status"]["short"], lg=g["league"]["id"], season=g["league"]["season"], rnd=g["league"].get("round"), h=[g["teams"]["home"]["id"], g["teams"]["home"]["name"]], a=[g["teams"]["away"]["id"], g["teams"]["away"]["name"]], ft=g["score"]["fulltime"]), ensure_ascii=False) + "\n")
print(p, n)
