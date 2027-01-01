"""照补正四的盖法拼一张表，和代码里那张比：有当季的赛事、每天问伤停的计划。断网、只读。
盖法：主干的 crop_catalogue 裁存着的最新目录；一项赛事一季一季盖（目录有的用目录的，目录没有的留代码表的）；
起止用不了（倒着写，主干已经省掉）或者和代码表同一季一天都不重叠的，起止留代码表的，开关用新的。
用法：day2.py <数据分支检出目录> <时刻 ISO> <拼出来的表写到哪>"""
import copy, hashlib, json, sys
from datetime import date, datetime
from pathlib import Path
from zucai import stats_scope, stats_schedule
from zucai.league_registry import provider_entries
D, now, out = Path(sys.argv[1]), datetime.fromisoformat(sys.argv[2]), Path(sys.argv[3])
latest = json.loads((D / "state/catalogue/latest.json").read_text())["providers"]["apif"]
raw = (D / "state/catalogue" / latest["run_id"] / "apif-raw.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == latest["raw_sha256"]
CODE = stats_scope.CATALOGUE_PATH
code = json.loads(CODE.read_text()); codes = dict(provider_entries("apif"))
new = stats_scope.crop_catalogue(raw, {c: codes.get(c, {}) for c in code["leagues"]})
table = copy.deepcopy(code); kept = []
for c, seasons in new["leagues"].items():
    for y, flags in seasons.items():
        table["leagues"][c][y] = flags
        old, win = code["season_windows"][c].get(y), new["season_windows"][c].get(y)
        if win is None:
            if old is None: table["season_windows"][c].pop(y, None)
            kept.append((c, y, "起止倒着写", old)); continue
        if old is not None:
            (a0, a1), (b0, b1) = map(date.fromisoformat, old), map(date.fromisoformat, win)
            if b1 < a0 or a1 < b0: kept.append((c, y, "一天都不重叠", old, win)); continue
        table["season_windows"][c][y] = win
out.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
print("起止留代码表的", kept)
print("赛季数", sum(map(len, code["leagues"].values())), "→", sum(map(len, table["leagues"].values())))
def daily(path):
    stats_scope.CATALOGUE_PATH = path; stats_scope._catalogue.cache_clear()
    sel = stats_schedule.plan(None, None, None, now)
    units = list(stats_schedule.injury_units(sel, now))
    ask, no = [], {}
    for u in units:
        r = stats_scope.unsupported_reason(u["league_id"], u["season"], "injuries")
        if r is None: ask.append((u["league"], u["season"]))
        else: no.setdefault(r, []).append((u["league"], u["season"]))
    return ask, no, len(units), sorted((u["league"], u["season"]) for u in units)
a, b = daily(CODE), daily(out)
for name, x in (("代码表", a), ("盖上存着的目录", b)):
    print(name, "有当季的", x[2], "；问伤停", len(x[0]), sorted(x[0]))
    print("   不问", {k: len(v) for k, v in x[1].items()})
print("多出来有当季的", sorted(set(b[3]) - set(a[3])), "；少的", sorted(set(a[3]) - set(b[3])))
print("多问的", sorted(set(b[0]) - set(a[0])), "；少问的", sorted(set(a[0]) - set(b[0])))
