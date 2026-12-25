"""第 28 件：212 场被挡比赛，踢完的全部改用原件里的常规时间比分重算「同开球同比分」。用法：recheck_full.py <数据分支目录> <pair.json> <库> <输出 json>"""
import glob, json, sqlite3, sys, collections
from datetime import datetime, timezone
arc = sys.argv[1]; pair = json.load(open(sys.argv[2], encoding="utf-8")); db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[3], uri=True)
def utc(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(second=0, microsecond=0)
want = {str(p["id"]) for p in pair}; full = {}
for path in sorted(p for p in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json") if not p.endswith(".meta.json")):
    raw = open(path, "rb").read()
    if not any(("\"id\":%s," % i).encode() in raw or ("\"id\": %s," % i).encode() in raw for i in want): continue
    for r in json.loads(raw).get("response", []):
        fid = str(r["fixture"]["id"])
        if fid in want: full[fid] = (r["fixture"]["status"]["short"], [r["score"]["fulltime"]["home"], r["score"]["fulltime"]["away"]], [r["goals"]["home"], r["goals"]["away"]], r["fixture"]["date"])
print("被挡", len(pair), "原件里找到", len(full), "没找到", sorted(want - set(full))[:20])
diff = []; st = collections.Counter()
for p in pair:
    f = full.get(str(p["id"]))
    if f is None: st["原件里没有"] += 1; continue
    st[f[0]] += 1
    if f[0] in ("NS", "TBD", "PST"): continue
    same = []
    for c in p["cands"]:
        r = db.execute("select home_goals, away_goals from results where match_id=?", (c[0],)).fetchone()
        if r is not None and utc(c[1]) == utc(p["kickoff"]) and [r[0], r[1]] == f[1]: same.append(c[0])
    if sorted(same) != sorted(p["same"]) or f[1] != p["score"]: diff.append({"id": p["id"], "league": p["league"], "status_then": p["status"], "status_original": f[0], "score_then": p["score"], "fulltime": f[1], "goals": f[2], "same_then": p["same"], "same_now": same})
json.dump({"status": dict(st), "diff": diff}, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("原件里的状态", dict(st)); print("和早上不一样的", len(diff))
for d in diff: print(d)
