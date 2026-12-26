"""写单时数数：2023 年以来开奖记录里认不出的队名，能不能靠「同一天前后一天、对手认得、全场比分一样」在比赛库里找到是哪支队。只读、断网。
用法 anchor2.py <开奖记录目录> <库文件> <输出 json>。"""
import json, sys, sqlite3, pathlib, collections
from contextlib import closing
from zucai import sfc_draws_half as H
d = pathlib.Path(sys.argv[1]); dbp = pathlib.Path(sys.argv[2]).resolve()
with closing(sqlite3.connect(dbp.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
    games = H._Games(lambda table, *fields: db.execute(f"SELECT {','.join(fields)} FROM {table}").fetchall())
    tname = dict(db.execute("SELECT id, name FROM teams").fetchall())
byhome = collections.defaultdict(list); byaway = collections.defaultdict(list)
for (h, a), lst in games.games.items():
    for g in lst:
        byhome[h].append((a, g)); byaway[a].append((h, g))
rows = []
for p in sorted(d.glob("draws-202[3-6].jsonl")):
    rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
ev = collections.defaultdict(collections.Counter); occ = collections.Counter(); both = 0
for r in rows:
    for g in r["matches"]:
        if g["result"] == "*": continue
        day, score = H._day(g["date"]), H._score(g["score"])
        if not day or not score: continue
        home, away = games._teams(g, "home"), games._teams(g, "away")
        if home and away: continue
        if not home and not away:
            both += 1; occ[g["home"]] += 1; occ[g["away"]] += 1; continue
        if not home:
            occ[g["home"]] += 1
            for a in away:
                for h, x in byaway.get(a, ()):
                    if abs((x.day - day).days) <= 1 and x.full == score: ev[g["home"]][h] += 1
        else:
            occ[g["away"]] += 1
            for h in home:
                for a, x in byhome.get(h, ()):
                    if abs((x.day - day).days) <= 1 and x.full == score: ev[g["away"]][a] += 1
kinds = collections.Counter(); out = {}
for name, n in occ.items():
    c = ev.get(name) or collections.Counter()
    if not c: k = "没有证据"
    elif len(c) == 1: k = "证据一致（2 场以上）" if sum(c.values()) >= 2 else "证据只有 1 场"
    else:
        top = c.most_common(2)
        k = "指向不止一支队"
    kinds[k] += 1
    out[name] = {"出现": n, "类": k, "候选": {tname.get(t, str(t)): v for t, v in c.most_common(4)}}
print("认不出的写法", len(occ), "个；两边都认不出的场", both, "场")
for k, v in kinds.most_common(): print("  ", k, v, "个，出现", sum(o["出现"] for o in out.values() if o["类"] == k), "次")
for k in ("指向不止一支队", "没有证据"):
    print(k, "例：", [(n, o["出现"], o["候选"]) for n, o in sorted(out.items(), key=lambda kv: -kv[1]["出现"]) if o["类"] == k][:8])
print("证据一致例：", [(n, o["出现"], o["候选"]) for n, o in sorted(out.items(), key=lambda kv: -kv[1]["出现"]) if o["类"].startswith("证据一致")][:8])
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
