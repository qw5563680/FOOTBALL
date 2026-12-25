# T223 写单前：首发/球员里「同一人出现两次」的原件长什么样，哪一条该留。只读，断网。
import collections, json, os, re, sys, zipfile
held = json.load(open(sys.argv[1], encoding="utf-8")); zdir = sys.argv[2]
cache = {}
def load(loc):
    m = re.match(r"release:[^/]+/([^#]+)#(.+)\?fixture=(\d+)/(\w+)$", loc)
    if not m: return None
    z, member, fid, ep = m.groups(); zp = os.path.join(zdir, z)
    if not os.path.exists(zp): return None
    key = (z, member)
    if key not in cache:
        with zipfile.ZipFile(zp) as f:
            name = member if member in f.namelist() else next((n for n in f.namelist() if n.endswith(member.split("/")[-1])), None)
            cache.clear(); cache[key] = {str(r["fixture"]["id"]): r for r in json.load(f.open(name))["response"]} if name else {}
    return cache[key].get(fid)
NM = collections.Counter(); PN = collections.Counter(); L = collections.Counter(); Ldiff = collections.Counter(); Lstat = collections.Counter(); P = collections.Counter(); Pdiff = collections.Counter(); ex = []; nofile = 0
fx = {"lineups": set(), "players": set()}
for r in sorted(held, key=lambda r: r.get("raw") or ""):
    ep = r.get("endpoint"); loc = r.get("raw") or ""
    if ep not in fx or "?fixture=" not in loc: continue
    row = load(loc)
    if not row: nofile += 1; continue
    fid = row["fixture"]["id"]
    if fid in fx[ep]: continue
    if ep == "lineups":
        occ = collections.defaultdict(list)
        for t in row.get("lineups") or []:
            for sec in ("startXI", "substitutes"):
                for p in t.get(sec) or []:
                    pid = (p.get("player") or {}).get("id")
                    if type(pid) is int and pid > 0: occ[pid].append((t["team"]["id"], sec, p["player"]))
        dups = {k: v for k, v in occ.items() if len(v) > 1}
        if not dups: continue
        fx[ep].add(fid)
        # 球员统计里这个人怎么记：首发还是替补、踢了几分钟
        pst = {}
        for t in row.get("players") or []:
            for p in t.get("players") or []:
                g = ((p.get("statistics") or [{}])[0].get("games") or {})
                pst.setdefault((p.get("player") or {}).get("id"), []).append((t["team"]["id"], g.get("substitute"), g.get("minutes")))
        for pid, v in dups.items():
            teams = {x[0] for x in v}; secs = tuple(sorted(x[1] for x in v))
            kind = ("两队都有" if len(teams) > 1 else "同队") + ":" + "+".join(secs)
            L[kind] += 1
            a, b = v[0][2], v[1][2]
            NM[(kind, "名字不同" if a.get("name") != b.get("name") else "名字相同、号码不同" if a.get("number") != b.get("number") else "名字号码都相同")] += 1
            Ldiff[(kind, tuple(sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))) or ("完全相同",))] += 1
            s = pst.get(pid)
            Lstat[(kind, "球员统计没有这个人" if not s else "统计记首发" if any(x[1] is False for x in s) else "统计记替补" if any(x[1] is True for x in s) else "统计没写")] += 1
            if len(ex) < 5: ex.append((fid, row["league"]["name"], kind, [(x[1], x[2].get("name"), x[2].get("number"), x[2].get("pos"), x[2].get("grid")) for x in v], s))
    else:
        occ = collections.defaultdict(list)
        for t in row.get("players") or []:
            for p in t.get("players") or []:
                pid = (p.get("player") or {}).get("id")
                if type(pid) is int and pid > 0: occ[pid].append((t["team"]["id"], (p.get("statistics") or [{}])[0], (p.get("player") or {}).get("name")))
        dups = {k: v for k, v in occ.items() if len(v) > 1}
        if not dups: continue
        fx[ep].add(fid)
        for pid, v in dups.items():
            kind = "两队都有" if len({x[0] for x in v}) > 1 else "同队两次"
            P[kind] += 1
            PN[(kind, "名字不同" if len({x[2] for x in v}) > 1 else "名字相同")] += 1
            g = [x[1].get("games") or {} for x in v]
            same = all(x[1] == v[0][1] for x in v)
            mins = tuple(sorted(str(x.get("minutes")) for x in g))
            Pdiff[(kind, "两条统计完全相同" if same else "不同：一条有分钟一条没有" if sum(x.get("minutes") is not None for x in g) == 1 else "不同：都有分钟" if all(x.get("minutes") is not None for x in g) else "不同：都没有分钟")] += 1
print("取不到原件", nofile)
print("首发端点：有重复的比赛", len(fx["lineups"]), "重复的人次", sum(L.values())); print(" 类别", sorted(L.items(), key=lambda x: -x[1]))
print(" 两条差在哪", sorted(Ldiff.items(), key=lambda x: -x[1])[:10]); print(" 对照球员统计", sorted(Lstat.items(), key=lambda x: -x[1])[:10])
for e in ex: print("  ", e)
print("球员端点：有重复的比赛", len(fx["players"]), "重复的人次", sum(P.values())); print(" 类别", sorted(P.items(), key=lambda x: -x[1])); print(" 两条统计", sorted(Pdiff.items(), key=lambda x: -x[1]))
print("首发 名字", sorted(NM.items(), key=lambda x: -x[1])); print("球员 名字", sorted(PN.items(), key=lambda x: -x[1])); print("ok")
