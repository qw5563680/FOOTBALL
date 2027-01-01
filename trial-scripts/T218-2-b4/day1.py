"""存着的最新目录和代码里那张表差在哪（主干的 crop_catalogue）。用法：day1.py <数据分支检出目录>"""
import collections, hashlib, json, sys
from datetime import date
from pathlib import Path
from zucai import stats_scope
from zucai.league_registry import provider_entries
D = Path(sys.argv[1])
latest = json.loads((D / "state/catalogue/latest.json").read_text())["providers"]["apif"]
raw = (D / "state/catalogue" / latest["run_id"] / "apif-raw.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == latest["raw_sha256"]
codes = dict(provider_entries('apif'))
assert set(codes) == set(json.loads(stats_scope.CATALOGUE_PATH.read_text())['leagues']), (len(codes),)
code_table = json.loads(stats_scope.CATALOGUE_PATH.read_text())
registered = {c: codes.get(c, {}) for c in code_table["leagues"]}
new = stats_scope.crop_catalogue(raw, registered)
n = collections.Counter(); ex = collections.defaultdict(list)
for c in code_table["leagues"]:
    a, b = code_table["leagues"][c], new["leagues"].get(c)
    if b is None: n["新目录里没有这项赛事"] += 1; continue
    for y in b:
        if y not in a: n["新来的季"] += 1; ex["新来的季"].append((c, y))
        elif a[y] != b[y]: n["开关变了的季"] += 1; ex["开关变了的季"].append((c, y, [k for k in a[y] if a[y][k] != b[y][k]]))
    for y in a:
        if y not in b: n["新目录里不见的季"] += 1; ex["不见的季"].append((c, y))
    wa, wb = code_table["season_windows"][c], new["season_windows"].get(c, {})
    for y in wb:
        if y in wa and wa[y] != wb[y]:
            n["日期变了的季"] += 1
            (a0, a1), (b0, b1) = (map(date.fromisoformat, wa[y])), (map(date.fromisoformat, wb[y]))
            if b1 < a0 or a1 < b0: n["和代码表一天都不重叠"] += 1; ex["不重叠"].append((c, y, wa[y], wb[y]))
print("只补历史的", sum(bool(v.get("history_only")) for v in codes.values()), "登记", len(code_table["leagues"]), "季", sum(len(v) for v in code_table["leagues"].values()), dict(n))
print("新来的季按年", collections.Counter(y for _, y in ex["新来的季"]))
print("不重叠", ex["不重叠"]); print("开关变了", ex["开关变了的季"][:8]); print("不见的季", ex["不见的季"][:5])
