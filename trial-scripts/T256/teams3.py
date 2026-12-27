"""英冠、巴甲、法乙：2022 年 7 月以来每支队在库里叫什么、批没批过名字、接口编号认没认出。只读数据分支的存档文件。"""
import json, sys, collections
d = sys.argv[1]; man = json.load(open(d + "/feed_manifest.json")); C = man["columns"]
T = {}
for l in open(d + "/teams.jsonl", encoding="utf-8"):
    r = dict(zip(C["teams"], json.loads(l))); a = r["aliases"]; r["aliases"] = json.loads(a) if isinstance(a, str) else (a or []); T[r["id"]] = r
api = json.load(open(d + "/api_football.json")); fd = json.load(open(d + "/fd_alias.json"))
OK = {"approved", "auto_verified"}
byname = collections.defaultdict(set)
for lg, es in api.items():
    for pid, e in es.items():
        if e.get("status") in OK and e.get("canonical"): byname[e["canonical"]].add((pid, lg))
fdok = {lg: {e["canonical"] for e in es.values() if e.get("status") in OK} for lg, es in fd.items()}
G = collections.defaultdict(lambda: collections.Counter()); src = collections.defaultdict(collections.Counter)
for l in open(d + "/matches.jsonl", encoding="utf-8"):
    m = dict(zip(C["matches"], json.loads(l)))
    if m["league"] not in ("英冠", "巴甲", "法乙"): continue
    k = m["kickoff_utc"]; y = int(k[:4]); s = y if m["league"] == "巴甲" else y - (int(k[5:7]) < 7)
    src[m["league"], s][m["source"], m["status"]] += 1
    if s >= 2022 and m["status"] != "cancelled":
        for t in (m["home_team_id"], m["away_team_id"]): G[m["league"]][t, s] += 1
for lg in ("英冠", "巴甲", "法乙"):
    print("==", lg, {s: dict((f"{a}/{b}", n) for (a, b), n in v.items()) for (l, s), v in sorted(src.items()) if l == lg and s >= 2022})
    ts = {t for t, s in G[lg]}; k = collections.Counter(); rows = []
    for t in ts:
        n = T[t]["name"]; ids = byname.get(n, set()); bound = sorted({a for a in T[t]["aliases"] if str(a).startswith("apif:")})
        zh = any("一" <= c <= "鿿" for c in n); ss = {s: G[lg][t, s] for s in range(2022, 2028) if G[lg][t, s]}
        kind = ("中文名" if zh else "英文名", "有接口编号" if ids or bound else "没有接口编号", "football-data 名批过" if n in fdok.get(lg, ()) else "football-data 名没批"); k[kind] += 1
        rows.append((kind, n, t, sorted({p for p, _ in ids}), sorted({l for _, l in ids})[:3], bound[:2], ss))
    print(len(ts), "支", dict(k)); [print("  ", *r) for r in sorted(rows, key=lambda r: (r[0], r[1])) if r[0][1] == "没有接口编号" or r[0][0] == "英文名"]
