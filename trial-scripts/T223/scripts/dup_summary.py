# T223 现状的数：首发名单里同一个球员编号出现两次的，是什么样。只读。
# 每场取附件里最后一份回答（附件、原件按名字排序，后面的盖前面的）。用法：dup_summary.py <附件目录> <输出 json>
import collections, json, os, sys, unicodedata, zipfile
zdir = sys.argv[1]; latest = {}
for z in sorted(x for x in os.listdir(zdir) if x.endswith(".zip")):
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            for m in data.get("response") or []:
                rows = []
                for side in m.get("lineups") or []:
                    tid = (side.get("team") or {}).get("id")
                    for role, key in (("首发", "startXI"), ("替补", "substitutes")):
                        for p in side.get(key) or []:
                            q = p.get("player") or {}
                            if type(q.get("id")) is int and q["id"] > 0: rows.append((q["id"], tid, role, q.get("name") or ""))
                latest[str(m["fixture"]["id"])] = (rows, m["fixture"]["status"]["short"])
def norm(s): return "".join(ch for ch in unicodedata.normalize("NFKD", s.casefold()) if ch.isalnum())
seen = collections.Counter(); dupfx = {}; byid = collections.defaultdict(list)
for fid, (rows, status) in latest.items():
    cnt = collections.Counter(r[0] for r in rows)
    for pid in cnt: seen[pid] += 1
    d = {pid: [r for r in rows if r[0] == pid] for pid, n in cnt.items() if n > 1}
    if d:
        dupfx[fid] = d
        for pid in d: byid[pid].append(fid)
kind = collections.Counter(); fxkind = collections.Counter()
for fid, d in dupfx.items():
    ks = set()
    for pid, occ in d.items():
        names = {norm(o[3]) for o in occ}; teams = {o[1] for o in occ}; roles = sorted(o[2] for o in occ)
        k = ("名字不一样" if len(names) > 1 else "名字一样") + "·" + ("同一队" if len(teams) == 1 else "两队各一个") + "·" + "+".join(roles)
        kind[k] += 1; ks.add("名字不一样" if len(names) > 1 else "名字一样")
    fxkind["/".join(sorted(ks))] += 1
print("有首发名单的场", sum(1 for r, _ in latest.values() if r), "；有重复编号的场", len(dupfx), "；重复的编号", len(byid))
print("按场", dict(fxkind)); print("按一次重复", dict(kind.most_common()))
multi = {pid: fx for pid, fx in byid.items() if len(fx) > 1}
print("在不止一场重复的编号", len(multi), "涉及场", len({f for fx in multi.values() for f in fx}), "；只重复一场的编号", len(byid) - len(multi))
print("这些重复过的编号，单独出现（没重复）的场次合计", sum(seen[pid] - len(fx) for pid, fx in byid.items()))
json.dump({"dupfx": {f: {str(p): o for p, o in d.items()} for f, d in dupfx.items()}, "byid": {str(p): fx for p, fx in byid.items()}, "seen": {str(p): seen[p] for p in byid}}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False); print("ok")
