"""英冠、巴甲、法乙 2022 赛季起出场过的球队，各在接口对照表里是什么状况。用法：python3 -I scope3.py <tk256 目录>"""
import json, sys
from collections import defaultdict
d = sys.argv[1]
man = json.load(open(d + "/feed_manifest.json", encoding="utf-8"))["columns"]
teams = {}
for line in open(d + "/teams.jsonl", encoding="utf-8"):
    r = json.loads(line); r = dict(zip(man["teams"], r)) if isinstance(r, list) else r; teams[r["id"]] = r["name"]
ap = json.load(open(d + "/main/api_football.json", encoding="utf-8")); fd = json.load(open(d + "/main/football_data_co_uk.json", encoding="utf-8"))
OK = {"approved", "auto_verified"}
byname = defaultdict(list)
for lg, g in ap.items():
    for pid, e in g.items():
        if e.get("status") in OK: byname[e["canonical"]].append((pid, lg, e))
clubs = defaultdict(lambda: defaultdict(set))
for line in open(d + "/matches.jsonl", encoding="utf-8"):
    r = json.loads(line); r = dict(zip(man["matches"], r)) if isinstance(r, list) else r
    if r["league"] not in ("英冠", "巴甲", "法乙") or r["status"] == "cancelled": continue
    k = r["kickoff_utc"]; y, m = int(k[:4]), int(k[5:7]); s = y if r["league"] == "巴甲" else y - (m < 7)
    if s < 2023: continue
    for t in (r["home_team_id"], r["away_team_id"]): clubs[r["league"]][teams[t]].add(s)
for lg, names in clubs.items():
    a, b, c = [], [], []
    fdnames = {e["canonical"] for e in fd.get(lg, {}).values() if e.get("status") in OK and e.get("canonical")}
    for n in sorted(names):
        es = byname.get(n, [])
        free = [(p, l) for p, l, e in es if "binding_scope" not in e or lg in e["binding_scope"].get("leagues", [])]
        if free: a.append((n, free[0][0], [l for _, l in free]))
        elif es: b.append((n, es[0][0], [(l, e["binding_scope"].get("leagues"), e["binding_scope"].get("from_utc") or e["binding_scope"].get("kickoff_from_utc")) for _, l, e in es]))
        else: c.append((n, n in fdnames, sorted(names[n])))
    print(f"\n{lg}：2023 赛季起 {len(names)} 支；对照现成能用 {len(a)}，有编号但限了赛事 {len(b)}，没有编号 {len(c)}")
    print(" 能用：", "、".join(f"{n}{p}" for n, p, _ in a))
    print(" 限了赛事：", b)
    print(" 没有编号：", "、".join(f"{n}{'' if f else '（fd 表里也没有正式名）'}{y[0]}–{y[-1]}" for n, f, y in c))
