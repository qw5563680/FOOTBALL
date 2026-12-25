# 82 项赛事里，哪些靠固定规矩认赛季、哪些靠日期表。用法：who_uses_table.py <程序根目录>
import sys
from datetime import UTC, datetime
sys.path.insert(0, sys.argv[1] + "/src")
from zucai.stats_direct import technical_competitions
from zucai.stats_link import provider_season
fixed, table = [], []
when = datetime(2026, 12, 23, tzinfo=UTC)
for lid, item in sorted(technical_competitions().items()):
    try:
        provider_season(when, lid)
        fixed.append((lid, item["league"]))
    except ValueError:
        table.append((lid, item["league"]))
print("固定规矩", len(fixed), "项：", " ".join(n for _, n in fixed))
print("靠日期表", len(table), "项：", " ".join(n for _, n in table))
