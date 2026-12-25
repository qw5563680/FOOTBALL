"""重试名单上「fd 多来源赛果关系有身份冲突或多候选」挡下的 33 场：从数据分支存着的赛季页原件里取两队的接口编号和名字，
和 football-data 那一场（同联赛、同开球分钟）比主客和 90 分钟比分。只读。
用法：wit3.py <数据分支目录> <重试名单 csv> <matches.jsonl> <results.jsonl> <teams.jsonl> <输出 json>"""
import collections, csv, glob, hashlib, json, sys
arc, out = sys.argv[1], sys.argv[6]
rows = {r["provider_match_id"]: r for r in csv.DictReader(open(sys.argv[2], encoding="utf-8", newline="")) if r["outcome"] == "挡下" and r["reason"].startswith("fd 多来源赛果关系")}
T = [json.loads(l) for l in open(sys.argv[5], encoding="utf-8")]
names = {t[0]: t[1] for t in T}
bound = {}
for t in T:
    for a in (json.loads(t[2]) if isinstance(t[2], str) else (t[2] or [])):
        if a.startswith("apif:") and ":team:" in a: bound[a] = t[0]
res = {}
for l in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(l); res[r[0]] = (r[1], r[2])
fd = collections.defaultdict(list)
for l in open(sys.argv[3], encoding="utf-8"):
    m = json.loads(l)
    if m[1] == "fd": fd[(m[2], m[5][:16])].append(m)
found = {}
files = sorted(p for p in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json") if not p.endswith(".meta.json"))
for p in files:
    raw = open(p, "rb").read()
    if not any(("\"id\":%s," % i).encode() in raw or ("\"id\": %s," % i).encode() in raw for i in rows): continue
    doc = json.loads(raw); sha = hashlib.sha256(raw).hexdigest()
    for r in doc.get("response", []):
        i = str(r["fixture"]["id"])
        if i in rows: found[i] = (p[len(arc) + 1:], sha, r)
print("33 场里原件找到", len(found), "没找到", sorted(set(rows) - set(found))[:5])
recs = []; per = collections.defaultdict(lambda: collections.Counter())
for i, (path, sha, r) in sorted(found.items()):
    lg = rows[i]["league"]; k = r["fixture"]["date"][:16]
    h, a = r["teams"]["home"], r["teams"]["away"]; ft = r["score"]["fulltime"]
    cands = fd.get((lg, k), [])
    hb, ab = bound.get(f"apif:{lg}:team:{h['id']}"), bound.get(f"apif:{lg}:team:{a['id']}")
    ok = []
    for m in cands:
        side_ok = (hb is None or hb == m[3]) and (ab is None or ab == m[4]) and (hb is not None or ab is not None)
        sc = res.get(m[0]); sc_ok = sc is not None and (ft["home"], ft["away"]) == sc
        if side_ok and sc_ok: ok.append(m)
    unb = [(x["id"], x["name"], "主" if x is h else "客") for x in (h, a) if bound.get(f"apif:{lg}:team:{x['id']}") is None]
    rec = dict(id=i, league=lg, kickoff=k, home=[h["id"], h["name"], names.get(hb)], away=[a["id"], a["name"], names.get(ab)], status=r["fixture"]["status"]["short"], ft=[ft["home"], ft["away"]],
               fd=[[m[0], names.get(m[3]), names.get(m[4]), list(res.get(m[0], ()))] for m in cands], strict=len(cands) == 1 and len(ok) == 1, path=path, sha256=sha)
    recs.append(rec)
    for tid, nm, side in unb:
        target = names.get(ok[0][3] if side == "主" else ok[0][4]) if len(ok) == 1 else None
        per[(lg, tid, nm)][(target, rec["strict"])] += 1
json.dump(recs, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, c in sorted(per.items()): print(k, dict(c))
print("两边都没绑的场", sum(1 for x in recs if x["home"][2] is None and x["away"][2] is None), "；状态", collections.Counter(x["status"] for x in recs).most_common())
print("ok")
