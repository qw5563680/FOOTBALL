"""竞彩窗口挡下的接口比赛：逐场取两队编号，看每支队有没有生效对照、在不在 T209 试算名单里。只读。
用法：classify.py <数据分支目录> <主干目录> <库> <输出 json>"""
import collections, csv, json, re, sqlite3, sys
arc, main, dbp, out = sys.argv[1:5]
A = arc + "/state/audit/"
rows = list(csv.DictReader(open(A + "apif_identity_retry_targets.csv", encoding="utf-8", newline="")))
jcw = [r for r in rows if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全")]
pages = {r["raw_sha256"]: r["raw_path"] for r in csv.DictReader(open(A + "apif_identity_retry.csv", encoding="utf-8-sig", newline=""))}
fx = {}
for sha in {r["raw_sha256"] for r in jcw}:
    doc = json.load(open(arc + "/" + pages[sha], encoding="utf-8"))
    body = doc.get("response") if isinstance(doc, dict) else None
    if body is None and isinstance(doc, dict):
        body = (doc.get("payload") or doc.get("data") or {}).get("response")
    for item in body:
        fx[(sha, str(item["fixture"]["id"]))] = item
alias = json.load(open(main + "/data/team_aliases/api_football.json", encoding="utf-8"))
groups, sec = {}, ""
for line in open(main + "/docs/tasks/T209-trial/groups-48h.txt", encoding="utf-8"):
    if line.startswith("## "):
        sec = line[3:].split("：")[0].split("，")[0].strip(); continue
    m = re.match(r"apif:(\d+) (\S+) (\d+) (.+)$", line.strip())
    if m: groups.setdefault((m[2], m[1]), []).append((sec, m[4]))
cand = {}
for name in ("apif_suspected_duplicates.csv", "apif_held_unbound.csv"):
    for r in csv.DictReader(open(A + name, encoding="utf-8", newline="")):
        if "竞彩窗口" in r["reason"] or r["reason"].startswith("jc 候选身份不全"):
            cand[r["provider_match_id"]] = json.loads(r["candidates"] or "[]")
db = sqlite3.connect(f"file:{dbp}?mode=ro&immutable=1", uri=True)
def jc(mid):
    r = db.execute("select m.kickoff_utc, h.name, a.name, m.status, m.counterpart_id from matches m join teams h on h.id=m.home_team_id join teams a on a.id=m.away_team_id where m.match_id=?", (mid,)).fetchone()
    return r
res = []
for r in jcw:
    item = fx.get((r["raw_sha256"], r["provider_match_id"]))
    rec = dict(id=r["provider_match_id"], league=r["league"], kickoff=r["kickoff_utc"], reason=r["reason"][:6], missing=item is None)
    if item:
        rec["status"] = item["fixture"]["status"]["short"]; rec["round"] = item["league"].get("round")
        rec["score"] = [item["goals"]["home"], item["goals"]["away"]]
        sides = []
        for side in ("home", "away"):
            t = item["teams"][side]; tid = str(t["id"])
            e = (alias.get(r["league"]) or {}).get(tid)
            g = groups.get((r["league"], tid))
            sides.append(dict(id=tid, name=t["name"], bound=bool(e) and e.get("status"), canonical=e and e.get("canonical"), t209=g))
        rec["sides"] = sides
    cs = cand.get(r["provider_match_id"])
    rec["cands"] = None if cs is None else [[c, *(jc(c) or ("库里没有",))] for c in cs]
    res.append(rec)
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("场", len(res), "原件里没找到", sum(x["missing"] for x in res), "没有候选记录", sum(x["cands"] is None for x in res))
c = collections.Counter()
for x in res:
    if x["missing"]: c[(x["league"], "原件没有")] += 1; continue
    b = sum(bool(s["bound"]) for s in x["sides"]); g = sum(bool(s["t209"]) and not s["bound"] for s in x["sides"])
    c[(x["league"], f"有对照{b}／试算名单里{g}／都没有{2 - b - g}")] += 1
for k, v in sorted(c.items()): print(v, *k)
print(collections.Counter(x.get("status") for x in res).most_common())
print("ok")
