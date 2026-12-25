# 新赛季的比赛靠哪条路进库：每天按日期读（daily）还是只靠整季页（比分刷新，范围从目录来）。用法：new_season_path.py <程序根目录>
import sys
from collections import Counter
sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S
from zucai.league_registry import provider_entries
entries = provider_entries("apif")
table = S._catalogue(S.CATALOGUE_PATH)
print("登记的赛事", len(entries), "项；各项的采法：", dict(Counter((e.get("mode"), bool(e.get("daily")), bool(e.get("backfill"))) for e in entries.values())))
rows = []
for code, e in entries.items():
    w = table["season_windows"].get(code, {})
    last = max(w, key=int)
    rows.append((w[last][1], e["config"].get("league") or e.get("league") or code, int(last), w[last][0], bool(e.get("daily")), e.get("mode")))
only_pages = [r for r in rows if not r[4]]
print("不是每天按日期读的（新赛季只能靠整季页进来）：", len(only_pages), "项")
cal = sorted(r for r in only_pages if r[0] < "2027-01-01")
print("其中表里最新一季 2026 年底前已经结束的：", len(cal), "项：", " ".join(f"{r[1]}{r[2]}（到{r[0][5:]}）" for r in cal))
mid = sorted(r for r in only_pages if "2027-01-01" <= r[0])
print("最新一季 2027 年才结束的：", len(mid), "项：", " ".join(f"{r[1]}{r[2]}（到{r[0]}）" for r in mid))
daily = sorted(r for r in rows if r[4])
print("每天按日期读的：", len(daily), "项：", " ".join(f"{r[1]}" for r in daily))
