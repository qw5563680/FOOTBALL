# T223：负分钟的牌，逐张对照同一份原件里的「球员统计」（踢了几分钟）和换人事件，看这张牌是不是在场上吃的。只读，断网。
import collections, csv, glob, itertools, json, os, re, sys, zipfile
csv.field_size_limit(10**9)
held = json.load(open(sys.argv[1], encoding="utf-8")); zdir = sys.argv[2]; out = sys.argv[5]
files = [sys.argv[3]] + sorted(glob.glob(sys.argv[4] + "/*.csv"))
neg = set(); valid = {}
for row in itertools.chain.from_iterable(csv.DictReader(open(p, encoding="utf-8", newline="")) for p in files):
    if row["endpoint"] != "events": continue
    f = row["provider_fixture_id"]
    if row["outcome"] == "rejected" and row["detail"].startswith("事件时间须为非负"): neg.add(f)
    elif row["outcome"] == "ingested":
        try: d = json.loads(row["detail"])
        except Exception: continue
        valid[f] = max(valid.get(f, 0), len(d.get("valid_keys") or []))
print("审计里事件有负分钟被拒的比赛", len(neg), "其中有入库记录", sum(1 for f in neg if valid.get(f)), "进库事件合计", sum(valid.get(f, 0) for f in neg))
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
recs = {r["fixture"]: r for r in held if r["endpoint"] == "events" and r["fixture"] in neg}
seen = 0; cards = collections.Counter(); red = collections.Counter(); yel = collections.Counter(); rows = []; cur = collections.Counter()
for f, r in sorted(recs.items(), key=lambda kv: kv[1].get("raw") or ""):
    row = load(r.get("raw") or "")
    if not row: continue
    seen += 1
    start, subs = set(), set()
    for t in row.get("lineups") or []:
        start |= {p["player"]["id"] for p in t.get("startXI") or []}; subs |= {p["player"]["id"] for p in t.get("substitutes") or []}
    mins = {}
    for t in row.get("players") or []:
        for p in t.get("players") or []:
            g = ((p.get("statistics") or [{}])[0].get("games") or {})
            mins[(p.get("player") or {}).get("id")] = (g.get("minutes"), g.get("substitute"))
    evs = row.get("events") or []
    insub = set()
    for e in evs:
        if e.get("type") == "subst":
            insub |= {(e.get("player") or {}).get("id"), (e.get("assist") or {}).get("id")}
    status = row["fixture"]["status"]["short"]
    for e in evs:
        el = (e.get("time") or {}).get("elapsed")
        if type(el) is not int or el >= 0: continue
        pid = (e.get("player") or {}).get("id"); det = e.get("detail")
        cards[(det, el)] += 1
        m = mins.get(pid, (None, None))[0]
        if pid in start: w = "首发，踢满（统计≥90 分钟）" if (m or 0) >= 90 else "首发，被换下" if pid in insub else "首发，没踢满也没被换下（统计 %s 分钟）" % ("有" if m else "没写")
        elif pid in subs: w = "替补，上过场" if (m or 0) > 0 or pid in insub else "替补，没上场"
        else: w = "不在两队名单里" if pid else "没有球员编号"
        (red if det == "Red Card" else yel)[w] += 1
        if det == "Red Card": rows.append(dict(fixture=f, league=row["league"]["name"], season=row["league"]["season"], date=row["fixture"]["date"][:10], home=row["teams"]["home"]["name"], away=row["teams"]["away"]["name"], team=(e.get("team") or {}).get("name"), player=(e.get("player") or {}).get("name"), minute=el, who=w, minutes=m, comments=e.get("comments"), status=status))
print("打开原件的比赛", seen, "负分钟的牌", sum(cards.values()), sorted(cards.items(), key=lambda x: -x[1]))
print("红牌", sum(red.values()), sorted(red.items(), key=lambda x: -x[1])); print("黄牌", sum(yel.values()), sorted(yel.items(), key=lambda x: -x[1]))
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0); print("ok")
