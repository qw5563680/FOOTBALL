# 每份整季原件：旁边 .meta.json 网址里的联赛、赛季，和正文里每一场写的一不一样；没有轮次的有几场
import glob, json, sys
from collections import Counter
from urllib.parse import urlparse, parse_qs
c = Counter()
for f in glob.glob(sys.argv[1] + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if f.endswith(".meta.json"): continue
    m = json.load(open(f + ".meta.json", encoding="utf-8")); q = parse_qs(urlparse(m["url"]).query); d = json.load(open(f, encoding="utf-8"))
    c["原件"] += 1; c["网址带的参数 " + ",".join(sorted(q))] += 1
    for r in d["response"]:
        l = r["league"]; c["场次"] += 1
        c["赛季一样" if (str(l["id"]), str(l["season"])) == (q["league"][0], q["season"][0]) else "赛季不一样"] += 1
        c["没有轮次"] += not (l.get("round") or "").strip()
print(dict(c))
