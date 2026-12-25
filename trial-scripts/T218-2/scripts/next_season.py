# 现在每天问伤停的赛事：下一个赛季在不在日期表里、到时候还问不问。用法：next_season.py <程序根目录>
import json
import sys
from datetime import UTC, datetime
sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S
from zucai.stats_direct import technical_competitions
from zucai.stats_schedule import injury_units, plan, unsupported
now = datetime(2026, 12, 23, 2, 40, tzinfo=UTC)
table = S._catalogue(S.CATALOGUE_PATH)
names = {lid: item["league"] for lid, item in technical_competitions().items()}
sel = plan(None, None, "injuries", now)
asked = [(u["league_id"], u["season"]) for u in injury_units(sel, now=now) if unsupported(u, {"unsupported": {}}) is None]
print("老名单（不看目录）里的赛事：", sorted(names.get(i, i) for i in S.LEGACY_INJURY_LEAGUES))
for lid, season in sorted(asked):
    windows = table["season_windows"].get(str(lid), {})
    nxt = season + 1
    print(names[lid], season, "窗口", windows.get(str(season)), "｜老名单" if lid in S.LEGACY_INJURY_LEAGUES else "｜看目录",
          "｜下一季", nxt, "在表里" if str(nxt) in windows else "不在表里", "→ 到时候问不问伤停：",
          S.unsupported_reason(lid, nxt, "injuries") or "问")
last = {}
for code, w in table["season_windows"].items():
    last[code] = max(int(y) for y in w)
from collections import Counter
print("82 项赛事，表里最新一季的年份分布：", dict(sorted(Counter(last.values()).items())))
ended = sorted((w[str(last[c])][1], names.get(int(c), c), last[c]) for c, w in table["season_windows"].items())
print("最新一季的窗口已经结束（末日早于 2026-12-23）的：", sum(1 for e in ended if e[0] < "2026-12-23"), "项")
print("最新一季的窗口在 2027-03-01 前结束的：", sum(1 for e in ended if e[0] < "2027-03-01"), "项；在 2027-07-01 前结束的：", sum(1 for e in ended if e[0] < "2027-07-01"), "项")
