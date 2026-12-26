"""写单时试算（不改任何文件）：假设 anchor2.json 里某几类写法批了，2023 年以来每期能连上库的场数变成多少。只读、断网。
用法 link2.py <开奖记录目录> <库文件> <anchor2.json> <类,类…>"""
import json, sys, sqlite3, pathlib, collections
from contextlib import closing
from zucai import sfc_draws_half as H
d = pathlib.Path(sys.argv[1]); dbp = pathlib.Path(sys.argv[2]).resolve(); anchor = json.load(open(sys.argv[3], encoding="utf-8")); kinds = set(sys.argv[4].split(","))
with closing(sqlite3.connect(dbp.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
    games = H._Games(lambda table, *fields: db.execute(f"SELECT {','.join(fields)} FROM {table}").fetchall())
    tid = {n: i for i, n in db.execute("SELECT id, name FROM teams").fetchall()}
added = 0
for name, o in anchor.items():
    if o["类"] in kinds and o["候选"]:
        top = max(o["候选"].items(), key=lambda kv: kv[1])[0]
        if top in tid:
            games.names[H._name(name)].add(tid[top]); added += 1
rows = []
for p in sorted(d.glob("draws-202[3-6].jsonl")):
    rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
why = collections.Counter(); per = []
for r in rows:
    ok = 0
    for g in r["matches"]:
        if g["result"] == "*": ok += 1; why["取消"] += 1; continue
        day, score = H._day(g["date"]), H._score(g["score"])
        home, away = games._teams(g, "home"), games._teams(g, "away")
        if not home or not away: why["队名没认出"] += 1; continue
        near = [x for h in home for a in away for x in games.games.get((h, a), ()) if abs((x.day - day).days) <= 1]
        if not near: why["库里没有这一场"] += 1; continue
        if not [x for x in near if x.full == score] and any(x.full is not None for x in near): why["全场比分对不上"] += 1; continue
        why["连上了"] += 1; ok += 1
    per.append(ok)
print("假设批了", sorted(kinds), "加进", added, "个写法 →", dict(why))
print("  14 场都连上", sum(1 for x in per if x == 14), "期；≥13 场", sum(1 for x in per if x >= 13), "；≥12 场", sum(1 for x in per if x >= 12), "；≥9 场", sum(1 for x in per if x >= 9), "；共", len(per), "期")
