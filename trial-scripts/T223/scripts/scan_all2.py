# T223 同类问题找全：把手上 80 个附件里全部批量原件过一遍（不只出错的场）。只读，断网。
# （第二版：同一场取最晚采的那份）数三样：① 负分钟的牌一共多少场；② 正常分钟的红牌给了当时不在场上的人（没上场的替补、已被换下的首发、名单外）；
# ③ 在某一场里「一个编号两个人」的球员编号，在别的场单独出现了多少次。
import collections, json, os, sys, zipfile
zdir, out = sys.argv[1], sys.argv[2]
RED = {"red card", "second yellow card", "yellow red card"}
fx = {}  # fixture -> 精简记录（同一场多份取事件最多的那份）
nfiles = 0
for z in sorted(os.listdir(zdir)):
    if not z.endswith(".zip"): continue
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            nfiles += 1
            for r in data.get("response") or []:
                try: fid = r["fixture"]["id"]
                except Exception: continue
                evs = r.get("events") or []; lus = r.get("lineups") or []
                parts = name.split("/"); stamp = (parts[-2] if len(parts) > 1 else "") + "_" + parts[-1].split("_")[1]
                rec = dict(k=stamp, n=len(evs) + sum(len(t.get("startXI") or []) for t in lus), league=(r.get("league") or {}).get("name"), season=(r.get("league") or {}).get("season"),
                           ev=[((e.get("time") or {}).get("elapsed"), (e.get("time") or {}).get("extra"), e.get("type"), e.get("detail"), (e.get("player") or {}).get("id"), (e.get("assist") or {}).get("id"), (e.get("team") or {}).get("id")) for e in evs],
                           lu=[(t.get("team", {}).get("id"), sec, (p.get("player") or {}).get("id"), (p.get("player") or {}).get("name"), (p.get("player") or {}).get("number")) for t in lus for sec in ("startXI", "substitutes") for p in (t.get(sec) or [])],
                           mins={(p.get("player") or {}).get("id"): ((p.get("statistics") or [{}])[0].get("games") or {}).get("minutes") for t in (r.get("players") or []) for p in (t.get("players") or [])})
                if fid not in fx or rec["k"] > fx[fid]["k"]: fx[fid] = rec
print("批量原件", nfiles, "份；比赛", len(fx), "；有事件的", sum(1 for r in fx.values() if r["ev"]), "；有首发的", sum(1 for r in fx.values() if r["lu"]))
negfx = collections.Counter(); negcards = 0; red_all = 0; redwho = collections.Counter(); redfx = collections.defaultdict(set); ex = []
clash = collections.defaultdict(set); occ = collections.defaultdict(list)
for fid, r in fx.items():
    start = {x[2] for x in r["lu"] if x[1] == "startXI"}; subs = {x[2] for x in r["lu"] if x[1] == "substitutes"}
    per = collections.defaultdict(list)
    for team, sec, pid, name, num in r["lu"]:
        if type(pid) is int and pid > 0: per[pid].append((team, sec, name, num))
    for pid, v in per.items():
        occ[pid].append((fid, len(v), tuple(sorted({x[2] or "" for x in v}))))
        if len(v) > 1 and len({x[2] for x in v}) > 1: clash[pid].add(fid)
    submin = collections.defaultdict(list)
    for el, extra, typ, det, pid, aid, team in r["ev"]:
        if typ == "subst" and type(el) is int:
            for x in (pid, aid):
                if x: submin[x].append(el + (extra or 0))
    n = 0
    for el, extra, typ, det, pid, aid, team in r["ev"]:
        if type(el) is int and el < 0: n += 1
        if typ == "Card" and (det or "").casefold() in RED and type(el) is int and el >= 0:
            red_all += 1
            if not r["lu"]: w = "这场没有首发名单，分不出"
            elif pid in start: w = "首发，这张牌之前已被换下" if any(m < el + (extra or 0) for m in submin.get(pid, ())) else "首发，在场上"
            elif pid in subs: w = "替补，上过场" if submin.get(pid) or (r["mins"].get(pid) or 0) > 0 else "替补，没上场"
            else: w = "不在两队名单里" if pid else "没有球员编号"
            redwho[w] += 1
            if w in ("替补，没上场", "首发，这张牌之前已被换下", "不在两队名单里"):
                redfx[w].add(fid)
                if len(ex) < 6: ex.append((fid, r["league"], r["season"], el, det, w))
    if n: negfx[fid] = n; negcards += n
print("① 负分钟事件：比赛", len(negfx), "事件", negcards)
print("② 正常分钟的红牌", red_all, sorted(redwho.items(), key=lambda x: -x[1])); print("   涉及比赛", {k: len(v) for k, v in redfx.items()}, "例", ex)
single = collections.Counter(); singlefx = set()
for pid, fs in clash.items():
    for fid, cnt, names in occ[pid]:
        if cnt == 1: single[pid] += 1; singlefx.add(fid)
print("③ 一个编号两个人的球员编号", len(clash), "个，出在", len(set().union(*clash.values())) if clash else 0, "场；这些编号在别的场单独出现", sum(single.values()), "次，涉及", len(singlefx), "场")
json.dump(dict(neg=sorted(negfx), redfx={k: sorted(v) for k, v in redfx.items()}, clash={str(k): sorted(v) for k, v in clash.items()}, single={str(k): v for k, v in single.items()}), open(out, "w", encoding="utf-8"), ensure_ascii=False)
print("ok")
