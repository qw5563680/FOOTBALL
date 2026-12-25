# 照 11-14 那份真目录数：要是加一条「新一季头 N 天照上一季的开关」，今天会多开哪些。只读、断网。
# 用法：grace_today.py <程序根目录>
import json
import sys
from datetime import date, timedelta

sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S  # noqa: E402
from zucai.league_registry import provider_entries  # noqa: E402

base = S._catalogue(S.CATALOGUE_PATH)
names = {code: e["config"]["league"] for code, e in provider_entries("apif").items()}
seen = date(2026, 11, 14)
flags = sorted({f for seasons in base["leagues"].values() for fl in seasons.values() for f in fl})
print("表里有的开关：", flags)
for days in (30, 60, 90):
    hit = []
    for code, seasons in base["leagues"].items():
        years = sorted(seasons, key=int)
        for prev, cur in zip(years, years[1:]):
            start = base["season_windows"][code].get(cur, [None])[0]
            if not start or date.fromisoformat(start) + timedelta(days=days) <= seen:
                continue
            for f in flags:
                if seasons[prev].get(f) is True and seasons[cur].get(f) is not True:
                    hit.append((names.get(code, code), cur, start, f))
    print(f"头 {days} 天：", len(hit), "处", hit)
# 另数：相邻两季，前一季开、后一季关的（登记的赛事里）
drop = {}
for code, seasons in base["leagues"].items():
    years = sorted(seasons, key=int)
    for prev, cur in zip(years, years[1:]):
        if seasons[prev].get("injuries") is True and seasons[cur].get("injuries") is False:
            drop.setdefault(names.get(code, code), []).append((cur, base["season_windows"][code].get(cur)))
print("登记的赛事里伤停开关前一季开、后一季关：", len(drop), "项", json.dumps(drop, ensure_ascii=False))
