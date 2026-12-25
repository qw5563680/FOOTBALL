# T223 写单前：负分钟的事件到底是什么——谁吃的牌（首发／替补／教练／名单外）、comments 写什么、同一场有没有正常的同人同牌
import collections, json, os, re, sys, zipfile
held = json.load(open(sys.argv[1], encoding="utf-8")); zdir = sys.argv[2]
recs = held if isinstance(held, list) else list(held.values())
print("记录", len(recs), "键", sorted(recs[0].keys())[:14])
cache = {}
def load(loc):
    m = re.match(r"release:[^/]+/([^#]+)#(.+)\?fixture=(\d+)/(\w+)$", loc)
    if not m: return None, None
    z, member, fid, ep = m.groups(); zp = os.path.join(zdir, z)
    if not os.path.exists(zp): return None, None
    key = (z, member)
    if key not in cache:
        with zipfile.ZipFile(zp) as f:
            name = member if member in f.namelist() else next((n for n in f.namelist() if n.endswith(member.split("/")[-1])), None)
            cache.clear(); cache[key] = {str(r["fixture"]["id"]): r for r in json.load(f.open(name))["response"]} if name else {}
    return cache[key].get(fid), ep
who = collections.Counter(); com = collections.Counter(); det = collections.Counter(); dup = collections.Counter(); status = collections.Counter(); seen = set(); ex = []
for r in sorted(recs, key=lambda r: r.get("raw_location") or ""):
    loc = r.get("raw") or ""; loc = loc if "?fixture=" in loc else ""
    if r.get("endpoint") != "events" or not loc: continue
    row, ep = load(loc)
    if not row or row["fixture"]["id"] in seen: continue
    seen.add(row["fixture"]["id"])
    start, subs, coach = set(), set(), set()
    for t in row.get("lineups") or []:
        start |= {p["player"]["id"] for p in t.get("startXI") or []}; subs |= {p["player"]["id"] for p in t.get("substitutes") or []}
        coach.add((t.get("coach") or {}).get("id"))
    evs = row.get("events") or []
    for e in evs:
        el = (e.get("time") or {}).get("elapsed")
        if type(el) is int and el < 0:
            pid = (e.get("player") or {}).get("id")
            w = "首发" if pid in start else "替补" if pid in subs else "教练" if pid in coach and pid else "名单外" if pid else "没有球员编号"
            who[(e.get("detail"), w)] += 1; com[str(e.get("comments"))[:30]] += 1; det[(e.get("type"), e.get("detail"), el)] += 1
            status[row["fixture"]["status"]["short"]] += 1
            same = [x for x in evs if x is not e and (x.get("player") or {}).get("id") == pid and x.get("type") == "Card" and type((x.get("time") or {}).get("elapsed")) is int and (x.get("time") or {}).get("elapsed") >= 0]
            dup[(e.get("detail"), "同一人另有正常分钟的牌" if same else "同一人没有别的牌")] += 1
            if len(ex) < 4 and e.get("detail") == "Red Card": ex.append((row["fixture"]["id"], row["league"]["name"], e.get("time"), (e.get("player") or {}).get("name"), w, e.get("comments"), [(x["time"]["elapsed"], x.get("detail")) for x in same]))
print("比赛", len(seen)); print("谁", sorted(who.items(), key=lambda x: -x[1])); print("comments", com.most_common(8)); print("类型", det.most_common(8)); print("同人", sorted(dup.items())); print("状态", status.most_common(5))
for x in ex: print("  ", x)
print("ok")
