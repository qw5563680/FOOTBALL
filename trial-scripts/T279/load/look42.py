"""装完以后看：拒收的原因；42 个赛事里哪些球队认成了正式球队、哪些有正式名字却没认出来。用法：look42.py <库> <rows616.jsonl>，在仓库副本里跑"""
import collections, csv, json, sqlite3, sys
from pathlib import Path
from zucai.identity_inventory import inventory
from zucai.league_registry import load_registry
db, rows = Path(sys.argv[1]), [json.loads(l) for l in open(sys.argv[2], encoding="utf-8")]
routes = load_registry()["providers"]["apif"]; new = {k: v["config"]["league"] for k, v in routes.items() if v.get("history_only") and v["config"]["api_country"] == "World"}; name = {v: k for k, v in new.items()}
bad = [r for r in csv.DictReader(open(db.parent / "state/audit/apif_rejected_rows.csv", encoding="utf-8")) if r["league"] in name]
print("拒收", len(bad), collections.Counter(r["reason"] for r in bad).most_common())
for r in bad[:0]: print(r)
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True); teams = dict(con.execute("select id,name from teams"))
games = {m[5:]: (l, h, a, s) for m, l, h, a, s in con.execute("select match_id,league,home_team_id,away_team_id,status from matches where source='apif'") if l in name}
print("进库", len(games), collections.Counter(v[3] for v in games.values()))
aliases = json.load(open("data/team_aliases/api_football.json", encoding="utf-8")); cat = json.load(open("data/identity_categories.json", encoding="utf-8"))["competitions"]; code = {v["config"]["league"]: k for k, v in routes.items()}
formal = collections.defaultdict(set)
for league, entries in aliases.items():
    if cat.get(code.get(league, ""), {}).get("category", "").startswith("club/men"):
        for n, x in entries.items():
            if isinstance(x, dict) and x.get("status") in ("approved", "auto_verified"): formal[n].add(x["canonical"])
nation = {x["provider_team_id"]: x["canonical"] for x in json.load(open("data/api_football/nations_senior_approvals.json", encoding="utf-8"))["senior_approvals"]} | {n: x["canonical"] for n, x in aliases["欧国联"].items()}
seen = {}
for r in rows:
    g = games.get(str(r[0]))
    if not g: continue
    for number, side in ((r[7], g[1]), (r[9], g[2])): seen.setdefault((g[0], str(number)), collections.Counter())[teams[side]] += 1
out = collections.defaultdict(collections.Counter); wrong = []
for (league, number), got in seen.items():
    national = routes[name[league]].get("identity_national"); want = ({nation[number]} if number in nation else set()) if national else formal.get(number, set())
    state = "没有正式名字" if not want else "认成了正式球队" if set(got) <= want else "有正式名字、没认出来"
    out["国家队" if national else "俱乐部"][state] += 1
    if want and not set(got) <= want: wrong.append((league, number, sorted(want), dict(got)))
for k, v in out.items(): print(k, dict(v))
print("有正式名字、没认出来的（赛事, 编号, 应当是, 现在挂在）", len(wrong))
for w in sorted(wrong): print("  ", w)
decisions = inventory(con, None).clubs.decisions; mine = {k: v for k, v in decisions.items() if k[0] in name}
print("程序对俱乐部这些组的判定", collections.Counter(v["section"] for v in mine.values()))
for (league, number), v in sorted(mine.items()):
    if v["section"] not in ("automatic", "previous"): print("  ", league, number, v.get("canonical"), v["section"], v.get("reason"), v.get("closest_hours"))
