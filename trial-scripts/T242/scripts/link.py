"""写单时数数：2023 年以来每期 14 场，照主干 sfc_draws_half._Games 认队名的办法，能连到比赛库里哪一场。只读、断网。
用法 link.py <开奖记录目录> <库文件>。单位写在每行里。"""
import json, sys, sqlite3, pathlib, collections
from contextlib import closing
from zucai import sfc_draws_half as H
d = pathlib.Path(sys.argv[1]); dbp = pathlib.Path(sys.argv[2]).resolve()
with closing(sqlite3.connect(dbp.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
    games = H._Games(lambda table, *fields: db.execute(f"SELECT {','.join(fields)} FROM {table}").fetchall())
    leagues = dict(db.execute("SELECT match_id, league FROM matches").fetchall())
rows = []
for p in sorted(d.glob("draws-202[3-6].jsonl")):
    rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
why = collections.Counter(); per = []; unknown = collections.Counter(); byleague = collections.Counter(); miss_league = collections.Counter()
for r in rows:
    ok = 0; star = 0
    for g in r["matches"]:
        if g["result"] == "*":
            why["取消"] += 1; star += 1; continue
        day, score = H._day(g["date"]), H._score(g["score"])
        if not day or not score:
            why["记录里没有日期或比分"] += 1; miss_league[g.get("league")] += 1; continue
        home, away = games._teams(g, "home"), games._teams(g, "away")
        if not home or not away:
            why["队名没认出"] += 1; miss_league[g.get("league")] += 1
            for side, ids in (("home", home), ("away", away)):
                if not ids: unknown[g[side] or g[side + "_short"]] += 1
            continue
        near = [x for h in home for a in away for x in games.games.get((h, a), ()) if abs((x.day - day).days) <= 1]
        if not near:
            why["库里没有这一场"] += 1; miss_league[g.get("league")] += 1; continue
        same = [x for x in near if x.full == score]
        if not same and any(x.full is not None for x in near):
            why["全场比分对不上"] += 1; miss_league[g.get("league")] += 1; continue
        why["连上了"] += 1; ok += 1
        byleague[leagues.get(min(x.match_id for x in (same or near)))] += 1
    per.append((r["issue_no"], ok, star))
print("期", len(rows), "场", sum(why.values()))
for k, v in why.most_common(): print("  ", k, v, "场")
print("14 场都连上（取消的不算缺）", sum(1 for _, ok, st in per if ok + st == 14), "期")
for n in (13, 12, 11, 10, 9):
    print(f"连上至少 {n} 场", sum(1 for _, ok, st in per if ok + st >= n), "期")
by_year = collections.defaultdict(lambda: [0, 0])
for i, ok, st in per:
    by_year["20" + i[:2]][0] += 1; by_year["20" + i[:2]][1] += (ok + st == 14)
print("分年（期数／14 场都连上）", dict(by_year))
print("认不出的队名", len(unknown), "个，出现", sum(unknown.values()), "次；最多的 12 个：", unknown.most_common(12))
print("没连上的场按开奖记录写的赛事（前 15）：", miss_league.most_common(15))
print("连上的场按库里的赛事（前 12）：", byleague.most_common(12))
