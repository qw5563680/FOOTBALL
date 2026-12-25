# 每天问伤停的是哪几项赛事（照程序自己的排法数）。用法：daily_inj.py <程序根目录>
import sys
from datetime import UTC, datetime
sys.path.insert(0, sys.argv[1] + "/src")
from zucai.stats_schedule import injury_units, plan, unsupported
from zucai.stats_scope import unsupported_reason
now = datetime(2026, 12, 23, 2, 40, tzinfo=UTC)
sel = plan(None, None, "injuries", now)
units = list(injury_units(sel, now=now))
asked = sorted((u["league"], u["season"]) for u in units if unsupported(u, {"unsupported": {}}) is None)
print("排到的赛事", len(units), "项；其中照规矩会问的", len(asked), "项：", asked)
from collections import Counter
print("不问的原因：", dict(Counter(unsupported(u, {"unsupported": {}}) for u in units if unsupported(u, {"unsupported": {}}) is not None)))
for code, name in ((98, "日职"), (292, "韩职"), (169, "中超"), (94, "葡超"), (848, "欧协联")):
    print(name, {y: unsupported_reason(code, y, "injuries") for y in (2024, 2025, 2026, 2027)})
print("排到但不问的：", sorted((u["league"], u["season"]) for u in units if unsupported(u, {"unsupported": {}}) is not None))
from zucai.stats_direct import technical_competitions
tc = technical_competitions()
print("能走技术数据这条路的赛事一共", len(tc), "项；排伤停的", len(sel["leagues"]), "项")
