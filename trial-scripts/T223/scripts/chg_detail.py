import collections, json, sys
ch = json.load(open(sys.argv[1], encoding="utf-8"))
held = json.load(open(sys.argv[2], encoding="utf-8"))
heldfx = collections.defaultdict(set)
for r in held: heldfx[r["endpoint"]].add(str(r["fixture"]))
last = {}
for r in ch: last[(r["k"][3], r["k"][2])] = r   # 已按（附件、原件名）排过序，后面的盖前面的
for ep in ("lineups", "players", "events"):
    rows = [r for (e, f), r in last.items() if e == ep]
    print("==", ep, "变了的比赛", len(rows), "其中在日报出错待核名单里", sum(1 for r in rows if r["k"][2] in heldfx[ep]), "状态", dict(collections.Counter(r["st"] for r in rows).most_common(6)))
    if ep == "lineups":
        c = collections.Counter(); dupstart = 0; n11 = 0
        for r in rows:
            p = r["proto"]; sk = collections.Counter(p["skip"]); st = p["starts"]
            both11 = st.get("home") == 11 and st.get("away") == 11
            n11 += both11
            team = {t[0]: (t[1] or 0, t[2] or 0) for t in p["team"]}
            ss = sum(v[0] for v in team.values()); sb = sum(v[1] for v in team.values())
            c[("跳过的首发", ss, "跳过的替补", sb, "两队首发都还是 11 人" if both11 else "有一队首发不足 11 人")] += 1
            if set(sk) - {"球员编号重复"}: c[("另有没编号的", tuple(sorted(sk.items())))] += 1
        for k, v in sorted(c.items(), key=lambda x: -x[1])[:12]: print("  ", k, v)
        print("   两队首发都还是 11 人的比赛", n11, "有一队不足 11 人的", len(rows) - n11)
    if ep == "players":
        c = collections.Counter(len([s for s in r["proto"]["skip"] if s == "球员编号重复"]) for r in rows); print("   每场跳过的球员统计行数", dict(sorted(c.items())))
        print("   每场存下的球员统计行数（最少、最多）", min(r["proto"]["n"] for r in rows), max(r["proto"]["n"] for r in rows))
    if ep == "events":
        neg = [r for r in rows if r["proto"]["neg"]]; print("   负分钟的牌", sum(r["proto"]["neg"] for r in neg), "张，", len(neg), "场；每场张数", dict(sorted(collections.Counter(r["proto"]["neg"] for r in neg).items())))
        print("   这些场里还有别的行被挡的", sum(1 for r in neg if r["proto"]["rej"]), "；没类型事件跳过的场", [(r["k"][2], r["st"], r["proto"]["skip"]) for r in rows if r["proto"]["skip"]])
        print("   按赛季", dict(sorted(collections.Counter(r["se"] for r in neg).items())))
print("ok")
