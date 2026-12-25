# T223 现状的数：附件里每场最后一份回答（附件、原件按名字排序，后面的盖前面的）里，负分钟的牌是什么样。只读。
# 用法：neg_summary.py <附件目录> <输出 json>
import collections, json, os, sys, zipfile
zdir = sys.argv[1]; latest = {}
for z in sorted(x for x in os.listdir(zdir) if x.endswith(".zip")):
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            for m in data.get("response") or []:
                if any(type((e.get("time") or {}).get("elapsed")) is int and e["time"]["elapsed"] < 0 for e in m.get("events") or []):
                    latest[str(m["fixture"]["id"])] = m
RED = {"red card", "second yellow card", "yellow red card"}
c = collections.Counter(); mins = collections.Counter(); kinds = collections.Counter(); who = collections.Counter(); out = []
for fid, m in latest.items():
    status = m["fixture"]["status"]["short"]
    start, bench, played, subbed_off = set(), set(), {}, set()
    for side in m.get("lineups") or []:
        start |= {(p.get("player") or {}).get("id") for p in side.get("startXI") or []}
        bench |= {(p.get("player") or {}).get("id") for p in side.get("substitutes") or []}
    for side in m.get("players") or []:
        for p in side.get("players") or []:
            st = (p.get("statistics") or [{}])[0].get("games") or {}
            played[(p.get("player") or {}).get("id")] = st.get("minutes")
    for e in m.get("events") or []:
        if (e.get("type") or "").casefold() == "subst":
            subbed_off.add((e.get("player") or {}).get("id")); subbed_off.add((e.get("assist") or {}).get("id"))
    for e in m.get("events") or []:
        t = e.get("time") or {}
        if type(t.get("elapsed")) is not int or t["elapsed"] >= 0: continue
        c["负分钟的事件"] += 1; kinds[(e.get("type"), e.get("detail"))] += 1; mins[t["elapsed"]] += 1; c["extra 不是空的"] += t.get("extra") is not None
        if (e.get("type"), (e.get("detail") or "").casefold() in RED) != ("Card", True): continue
        pid = (e.get("player") or {}).get("id"); mn = played.get(pid)
        if pid is None: k = "没有球员编号"
        elif pid in start: k = "首发·" + ("球员数据没给分钟" if mn is None else "踢满 90 分钟以上" if mn >= 90 else "踢了不到 90 分钟" + ("（有换人记录）" if pid in subbed_off else "（没有换人记录）"))
        elif pid in bench: k = "替补·" + ("没上场" if not mn else "上过场")
        else: k = "不在两队名单里" + ("（两队名单是空的）" if not start else "")
        who[k] += 1; out.append(dict(fixture=fid, status=status, minute=t["elapsed"], detail=e.get("detail"), player=(e.get("player") or {}).get("name"), pid=pid, who=k, minutes=mn, comments=e.get("comments")))
print("场", len(latest), dict(c)); print("种类", dict(kinds)); print("分钟", dict(sorted(mins.items())))
print("红牌", sum(who.values()), dict(who.most_common()))
print("红牌按比赛结束方式", dict(collections.Counter(o["status"] for o in out)))
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False); print("ok")
