# 正常分钟的红牌里「不在两队名单里」「没有球员编号」「没上场的替补」「已换下的首发」各是谁：打开这些场的原件看。只读，断网。
import collections, json, os, sys, zipfile
zdir = sys.argv[1]; scan = json.load(open(sys.argv[2], encoding="utf-8"))
RED = {"red card", "second yellow card", "yellow red card"}
c = collections.Counter(); det = collections.Counter(); ex = collections.defaultdict(list); done = set(); nored_stat = collections.Counter()
for z in sorted(os.listdir(zdir)):
    if not z.endswith(".zip"): continue
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            for r in json.load(f.open(name)).get("response") or []:
                fid = r["fixture"]["id"]
                lus = r.get("lineups") or []
                if fid in done or not lus or not r.get("events"): continue
                done.add(fid)
                start = {p["player"]["id"] for t in lus for p in t.get("startXI") or []}; subs = {p["player"]["id"] for t in lus for p in t.get("substitutes") or []}
                coach = {(t.get("coach") or {}).get("id") for t in lus} - {None}; coachn = {((t.get("coach") or {}).get("name") or "").casefold() for t in lus} - {""}
                # 球队统计里的红牌数
                stat_red = {}
                for t in r.get("statistics") or []:
                    for s in t.get("statistics") or []:
                        if s.get("type") == "Red Cards": stat_red[t["team"]["id"]] = s.get("value") or 0
                for e in r["events"]:
                    el = (e.get("time") or {}).get("elapsed")
                    if e.get("type") != "Card" or (e.get("detail") or "").casefold() not in RED or type(el) is not int or el < 0: continue
                    pl = e.get("player") or {}; pid = pl.get("id"); nm = (pl.get("name") or "").casefold()
                    if pid in start or pid in subs: continue
                    w = "是教练（编号对上）" if pid in coach else "是教练（名字对上）" if nm and nm in coachn else "名单外的人，有编号" if pid else "没有编号，有名字" if nm else "没有编号也没有名字"
                    c[w] += 1; det[(w, e.get("detail"))] += 1
                    tid = (e.get("team") or {}).get("id")
                    if tid in stat_red: nored_stat[(w, "球队统计红牌数=%s" % stat_red[tid])] += 1
                    if len(ex[w]) < 2: ex[w].append((fid, r["league"]["name"], el, e.get("detail"), pl.get("name"), e.get("comments")))
print("有首发名单的比赛里，正常分钟的红牌给了名单外的人", sum(c.values()), sorted(c.items(), key=lambda x: -x[1]))
print("牌的种类", sorted(det.items(), key=lambda x: -x[1])[:8]); print("同队的球队统计", sorted(nored_stat.items(), key=lambda x: -x[1])[:10])
for k, v in ex.items(): print(" ", k, v)
print("ok")
