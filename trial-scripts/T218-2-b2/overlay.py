"""照 T218-2 的盖法（坏的那一季单独退回更早那份）拼一张表，和代码里那张比每天问伤停的计划。断网、只读。
用法：overlay.py <代码表 json> <旧原件> <新原件> <日期 ISO> """
import copy, json, sys
from datetime import date, datetime
from pathlib import Path
from zucai import stats_scope, stats_schedule
code, old, new = (json.loads(Path(p).read_bytes()) for p in sys.argv[1:4]); now = datetime.fromisoformat(sys.argv[4])
def read(raw):
    out, bad = {}, []
    for route in raw["response"]:
        c = str(route["league"]["id"])
        if c not in code["leagues"]: continue
        seen = {}
        for s in route["seasons"]: seen.setdefault(s["year"], []).append(s)
        for y, v in seen.items():
            f = v[0]["coverage"]["fixtures"]
            flags = dict(statistics=f["statistics_fixtures"], events=f["events"], lineups=f["lineups"], players=f["statistics_players"], injuries=v[0]["coverage"]["injuries"])
            ok = len(v) == 1 and all(type(x) is bool for x in flags.values()) and v[0]["start"] <= v[0]["end"]
            if ok: out.setdefault(c, {})[str(y)] = (flags, [v[0]["start"], v[0]["end"]])
            else: bad.append(f"{c}/{y}")
    return out, bad
table = copy.deepcopy(code)
for raw in (old, new):
    good, bad = read(raw); print("坏的赛季", bad)
    for c, seasons in good.items():
        for y, (flags, window) in seasons.items():
            table["leagues"].setdefault(c, {})[y] = flags; table["season_windows"].setdefault(c, {})[y] = window
print("赛季数", sum(map(len, code["leagues"].values())), "→", sum(map(len, table["leagues"].values())), "；114：", {y: w for y, w in table["season_windows"]["114"].items() if y >= "2025"})
def daily(path):
    stats_scope.CATALOGUE_PATH = path; stats_scope._catalogue.cache_clear()
    sel = stats_schedule.plan(None, None, None, now)
    units = stats_schedule.injury_units(sel, now)
    ask, no = [], {}
    for u in units:
        r = stats_scope.unsupported_reason(u["league_id"], u["season"], "injuries")
        if r is None: ask.append((u["league"], u["season"]))
        else: no.setdefault(r, []).append((u["league"], u["season"]))
    return ask, no, sel.get("league_seasons")
p = Path(sys.argv[1]); q = Path(sys.argv[5]); q.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
a, b = daily(p), daily(q)
for name, x in (("代码表", a), ("盖上新目录", b)): print(name, "问", len(x[0]), sorted(x[0]), "；不问", {k: sorted(v) for k, v in x[1].items()}, "；明年那季", x[2])
