"""908 页装完、再走一趟全量并队以后，数这 241 个赛事里认对了多少，留给人的是哪几组。只读。
用法：PYTHONPATH=<装好两份名单的仓库副本>/src python -B after_load.py <库的副本.db>"""
import collections, json, pathlib, sqlite3, sys

from zucai.identity_inventory import inventory
from zucai.league_registry import load_registry

path = pathlib.Path(sys.argv[1]).resolve()
db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
new = {v["config"]["league"] for v in load_registry()["providers"]["apif"].values() if v.get("history_only")}
teams = {i: (n, json.loads(a) if isinstance(a, str) else a or []) for i, n, a in db.execute("SELECT id,name,aliases FROM teams")}
formal = {i for i, (n, _) in teams.items() if not n.startswith("apif:")}
used, bound = collections.Counter(), {}
for league, home, away in db.execute("SELECT league,home_team_id,away_team_id FROM matches"):
    if league in new:
        used[home] += 1
        used[away] += 1
for i in formal:
    for label in teams[i][1]:
        if label.startswith("apif:") and ":team:" in label:
            league, number = label.removeprefix("apif:").split(":team:")
            if league in new:
                bound[league, number] = teams[i][0]
print("这 241 个赛事里：比赛", sum(used.values()) // 2, "；挂了正式队的编号", len(bound), "；正式队", sum(1 for i in formal if used[i]), "支，队场", sum(used[i] for i in formal))
snapshot = inventory(db, None)
rows = [(k, v) for k, v in snapshot.clubs.decisions.items() if k[0] in new]
print("程序现在的判定", dict(collections.Counter(v["section"] for _, v in rows)))
for (league, number), row in rows:
    if row["section"] != "previous":
        print("  ", league, number, row.get("canonical"), row["section"], row.get("reason"), "场", len(row["matches"]))
