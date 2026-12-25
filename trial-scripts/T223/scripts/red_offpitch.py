# 同类的数：正常分钟的红牌里，有多少是给了当时不在场上的人（没上场的替补、已经被换下的首发）。只读。
# 每场取附件里最后一份回答（附件、原件按名字排序，后面的盖前面的）。用法：red_offpitch.py <附件目录> <输出 json>
import collections, json, os, sys, zipfile
zdir = sys.argv[1]; latest = {}
for z in sorted(x for x in os.listdir(zdir) if x.endswith(".zip")):
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            for m in data.get("response") or []:
                if any((e.get("type"), (e.get("detail") or "").casefold()) in {("Card", "red card"), ("Card", "second yellow card"), ("Card", "yellow red card")} for e in m.get("events") or []):
                    latest[str(m["fixture"]["id"])] = {k: m.get(k) for k in ("fixture", "league", "events", "lineups", "players")}
RED = {"red card", "second yellow card", "yellow red card"}
who = collections.Counter(); fx = collections.defaultdict(set); out = []
def minute(t): return None if type(t.get("elapsed")) is not int else t["elapsed"] + (t.get("extra") or 0)
for fid, m in latest.items():
    status = m["fixture"]["status"]["short"]
    start, bench, played, subs = set(), set(), {}, collections.defaultdict(list)
    for side in m.get("lineups") or []:
        start |= {(p.get("player") or {}).get("id") for p in side.get("startXI") or []}
        bench |= {(p.get("player") or {}).get("id") for p in side.get("substitutes") or []}
    for side in m.get("players") or []:
        for p in side.get("players") or []:
            played[(p.get("player") or {}).get("id")] = ((p.get("statistics") or [{}])[0].get("games") or {}).get("minutes")
    for e in m.get("events") or []:
        if (e.get("type") or "").casefold() == "subst":
            for key in ("player", "assist"): subs[(e.get(key) or {}).get("id")].append(minute(e.get("time") or {}))
    for e in m.get("events") or []:
        t = e.get("time") or {}
        if e.get("type") != "Card" or (e.get("detail") or "").casefold() not in RED or type(t.get("elapsed")) is not int or t["elapsed"] < 0: continue
        pid = (e.get("player") or {}).get("id"); at = minute(t); mn = played.get(pid)
        moved = [x for x in subs.get(pid, []) if x is not None and x < at]
        if pid is None: k = "没有球员编号"
        elif not start: k = "这场没有首发名单"
        elif pid in start: k = "首发·出牌前已被换下" if moved else "首发·在场上"
        elif pid in bench: k = "替补·出牌前已上场" if moved else ("替补·没上过场" if not mn and not subs.get(pid) else "替补·说不准")
        else: k = "不在两队名单里"
        who[(status in ("FT",), k)] += 1; fx[(status in ("FT",), k)].add(fid)
        if k in ("首发·出牌前已被换下", "替补·没上过场"): out.append(dict(fixture=fid, status=status, at=at, detail=e.get("detail"), player=(e.get("player") or {}).get("name"), pid=pid, who=k, comments=e.get("comments"), league=m["league"]["name"], season=m["league"]["season"]))
print("有红牌的场", len(latest))
for (ft, k), v in sorted(who.items(), key=lambda x: (-x[0][0], -x[1])): print("90 分钟打完" if ft else "加时或点球", k, "牌", v, "场", len(fx[(ft, k)]))
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False); print("ok")
