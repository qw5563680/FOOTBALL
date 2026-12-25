"""第 28 件：见证用的接口比赛，在数据分支存着的赛季页原件里各在哪一份。用法：originals.py <数据分支目录> <teams44.json> <输出 json>
同一场在几份原件里都有的，全记下（路径、SHA256）；用的时候取路径排在最后的一份。"""
import glob, hashlib, json, sys
arc = sys.argv[1]; t = json.load(open(sys.argv[2], encoding="utf-8"))
want = {w["api"] for x in t for w in x["witness"]} | {"1588908", "1588846", "1588906", "1630359", "1630401", "1639548", "1641131"}
found = {}
files = sorted(p for p in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json") if not p.endswith(".meta.json"))
for p in files:
    raw = open(p, "rb").read()
    if not any(("\"id\":%s," % i).encode() in raw or ("\"id\": %s," % i).encode() in raw for i in want): continue
    doc = json.loads(raw); sha = hashlib.sha256(raw).hexdigest()
    for r in doc.get("response", []):
        fid = str(r["fixture"]["id"])
        if fid in want:
            found.setdefault(fid, []).append({"path": p[len(arc) + 1:], "sha256": sha, "date": r["fixture"]["date"], "status": r["fixture"]["status"]["short"],
                "league": [r["league"]["id"], r["league"]["name"], r["league"]["season"], r["league"].get("round")],
                "home": [r["teams"]["home"]["id"], r["teams"]["home"]["name"]], "away": [r["teams"]["away"]["id"], r["teams"]["away"]["name"]],
                "goals": [r["goals"]["home"], r["goals"]["away"]], "fulltime": [r["score"]["fulltime"]["home"], r["score"]["fulltime"]["away"]],
                "extratime": [r["score"]["extratime"]["home"], r["score"]["extratime"]["away"]]})
json.dump(found, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("原件", len(files), "要找", len(want), "找到", len(found), "没找到", sorted(want - set(found))[:60])
