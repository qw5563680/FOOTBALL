"""T270 试做：联赛表里的一行怎么认回库里那一场。只读。
认法：① 库里有这一行自己的编号（fd:联赛:日期:主:客）就是它；
② 没有，就在同一联赛、开球日前后一天的比赛里，找「库里存的收盘胜平负价和表里这一行一模一样」的那一场（那些价当初就是导入程序从这一行写进去的）。
恰好一场才算对上；零场、多场都照实数，不猜。不看队名。
用法：python -I link_close.py <库> <联赛表文件夹>"""
import collections, csv, datetime as dt, io, pathlib, re, sqlite3, sys
db, folder = sys.argv[1:3]
LEAGUE = {"E0": "英超", "E1": "英冠", "SP1": "西甲", "I1": "意甲", "D1": "德甲", "F1": "法甲", "F2": "法乙", "N1": "荷甲", "P1": "葡超"}
slug = lambda s: re.sub("[^a-z0-9]+", "-", s.lower()).strip("-")
con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
known = {k for (k,) in con.execute("SELECT match_id FROM matches")}
stored = collections.defaultdict(dict)
for m, b, h, d, a in con.execute("SELECT match_id, bookmaker, h, d, a FROM closing_odds WHERE pool = 'had'"):
    stored[m][b] = (h, d, a)
by_day = collections.defaultdict(list)
for m, league, k in con.execute("SELECT match_id, league, kickoff_utc FROM matches"):
    if m in stored: by_day[league, k[:10]].append(m)
edge = con.execute("SELECT max(kickoff_utc) FROM closing_odds JOIN matches USING (match_id)").fetchone()[0][:10]
last = con.execute("SELECT max(kickoff_utc) FROM matches JOIN results USING (match_id)").fetchone()[0][:10]
note = collections.defaultdict(collections.Counter); kind = collections.Counter(); ah = collections.Counter()
for f in sorted(pathlib.Path(folder).glob("*.csv")):
    code = f.name.split("-")[0]
    if code not in LEAGUE: continue
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        if not r.get("HomeTeam") or not r.get("FTHG"): continue
        day = dt.datetime.strptime(r["Date"], "%d/%m/%Y").date(); c = note[LEAGUE[code]]
        if day.isoformat() > last: c["库截止以后踢的"] += 1; continue
        c["表里踢完的"] += 1
        row = {}
        for book in ("PS", "B365", "Avg", "Max"):
            try: v = tuple(float(r.get(f"{book}C{x}", "")) for x in "HDA")
            except ValueError: continue
            row[book] = v
        key = f"fd:{code}:{day:%Y%m%d}:{slug(r['HomeTeam'])}:{slug(r['AwayTeam'])}"
        if key in known:
            hit = [key]; c["① 自己的编号"] += 1
            if key in stored and any(stored[key].get(b) != v for b, v in row.items() if b in stored[key]): c["  ① 里价对不上的"] += 1
        else:
            near = [m for off in (-1, 0, 1) for m in by_day.get((LEAGUE[code], (day + dt.timedelta(days=off)).isoformat()), ())]
            hit = [m for m in near if row and stored[m] and set(stored[m]) <= set(row) and all(row[b] == v for b, v in stored[m].items())]
            if len(hit) == 1: c["② 靠收盘价认回"] += 1; kind[hit[0].split(":")[0]] += 1
            elif not hit: c[("认不回（零场，库里收盘价截止以后踢的）" if day.isoformat() >= edge else "认不回（零场）") if row else "认不回（表里这一行没有收盘价）"] += 1
            else: c["认不回（多场）"] += 1
        if len(hit) == 1:
            ok = all(r.get(k, "") not in ("", None) for k in ("AHCh", "AvgCAHH", "AvgCAHA"))
            ah["认回的里有收盘让球盘和平均价"] += ok; ah["认回的"] += 1
keys = ["表里踢完的", "① 自己的编号", "  ① 里价对不上的", "② 靠收盘价认回", "认不回（零场）", "认不回（零场，库里收盘价截止以后踢的）", "认不回（多场）", "认不回（表里这一行没有收盘价）", "库截止以后踢的"]
tot = collections.Counter()
for lg, c in note.items():
    print(lg, " ".join(f"{k.strip()} {c[k]}" for k in keys if c[k])); tot.update(c)
print("合计", " ".join(f"{k.strip()} {tot[k]}" for k in keys if tot[k]))
print("② 认回的是哪种编号", dict(kind)); print(dict(ah)); print("库里最晚一场有赛果的", last, "；最晚一场有收盘价的", edge)
