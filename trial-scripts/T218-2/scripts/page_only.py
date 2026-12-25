# 整季页那条路管哪些赛事（登记里 verified + import + backfill），其中不按日期读的各有几项、最新一季什么时候结束。
# 用法：page_only.py <程序根>  （只读，不联网）
import sys
from collections import Counter

sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S
from zucai.league_registry import load_registry, provider_entries

entries = provider_entries("apif")
registry = load_registry()
table = S._catalogue(S.CATALOGUE_PATH)["season_windows"]
print("download_policy.scope =", registry["download_policy"]["scope"])
print("status 分布", dict(Counter(e["status"] for e in entries.values())))
eligible = {
    c: e
    for c, e in entries.items()
    if e["status"] == "verified" and e["mode"] == "import" and e["backfill"]
    and (e["relevant"] or registry["download_policy"]["scope"] == "all")
}
print("整季页那条路管的赛事", len(eligible), "项；其中每天也按日期读的", sum(bool(e.get("daily")) for e in eligible.values()))
rest = {c: e for c, e in entries.items() if c not in eligible}
print("不走整季页的", len(rest), "项：", " ".join(f"{e['config'].get('league')}({e['mode']},daily={bool(e.get('daily'))},backfill={bool(e.get('backfill'))},{e['status']})" for e in rest.values()))
only = {c: e for c, e in eligible.items() if not e.get("daily")}
ends = {}
for c, e in only.items():
    w = table.get(c, {})
    last = max(w, key=int)
    ends[c] = (w[last][1], e["config"].get("league"), int(last))
before = sorted(v for v in ends.values() if v[0] < "2027-01-01")
after = sorted(v for v in ends.values() if v[0] >= "2027-01-01")
print("只靠整季页的", len(only), "项：最新一季 2026 年底前已结束", len(before), "项；2027 年才结束", len(after), "项")
print("已结束且早于 2026-12-23 的", sum(v[0] < "2026-12-23" for v in ends.values()))
print("2027 年才结束的：", " ".join(f"{n}{y}（到{d}）" for d, n, y in after))
