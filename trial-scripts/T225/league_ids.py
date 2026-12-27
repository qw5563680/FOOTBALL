"""配积分表的 30 个联赛，各自在接口那边是哪个赛事编号：用库里 apif 比赛的编号去对存着的接口赛程原件。只读。
用法：league_ids.py <数据分支目录> <库> <league_zones.json> <输出 json>"""
import collections, glob, json, sqlite3, sys
arc, dbp, zp, out = sys.argv[1:5]
z = json.load(open(zp, encoding="utf-8"))["leagues"]
db = sqlite3.connect(f"file:{dbp}?mode=ro&immutable=1", uri=True)
lib = {}
for mid, lg in db.execute("select match_id, league from matches where source='apif'"): lib[mid.split(":", 1)[1]] = lg
src = collections.Counter(); 
for s, lg, n in db.execute("select source, league, count(*) from matches group by 1, 2"): src[(lg, s)] = n
seen = collections.defaultdict(collections.Counter); names = {}
for p in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if p.endswith(".meta.json"): continue
    d = json.load(open(p, encoding="utf-8"))
    for r in d.get("response") or []:
        lg = lib.get(str((r.get("fixture") or {}).get("id")))
        if lg in z:
            L = r.get("league") or {}; seen[lg][(L.get("id"), L.get("season"))] += 1; names[L.get("id")] = (L.get("name"), L.get("country"))
res = {}
for lg in z:
    ids = collections.Counter()
    for (i, s), n in seen[lg].items(): ids[i] += n
    res[lg] = dict(ids={str(i): n for i, n in ids.items()}, names={str(i): names[i] for i in ids}, seasons=sorted({s for (i, s) in seen[lg]}),
                   zone_seasons=sorted(z[lg]), lib={s: n for (l, s), n in src.items() if l == lg})
    print(lg, "接口编号", dict(ids), [names[i] for i in ids], "存着的赛季", res[lg]["seasons"], "库", res[lg]["lib"])
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False); print("ok")
