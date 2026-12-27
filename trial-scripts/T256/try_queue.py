"""对上以后，补采的队列认不认得这三个联赛：只数，不联网。"""
import sys, datetime as D
from collections import Counter
from zucai.stats_schedule import plan, match_units, index_units, injury_units, unsupported
from zucai.stats_scope import unsupported_reason, TECHNICAL_LEAGUES
from zucai.stats_link import provider_season
from zucai.stats_direct import technical_season, direct_league_id
now = D.datetime(2026, 12, 28, 6, tzinfo=D.timezone.utc)
sel = plan(None, None, None, now) if len(sys.argv) < 3 else None
print({40, 62, 71} <= TECHNICAL_LEAGUES, sel["leagues"][:40] if "leagues" in sel else sel.keys(), sel["seasons"], sel["endpoints"])
c, order = Counter(), []
for item, ctx in match_units(sys.argv[1], sel, now, daily=True, phase="tail", batch_order=True):
    if item["league_id"] in (40, 62, 71): c[item["league"], item["season"], item["endpoint"]] += 1
print("队列里", dict(c))
man = plan("40,62,71", "2023-2026", "index,injuries", now)
print("手动补：索引", [(u["league_id"], u["season"]) for u in index_units(man)], "伤停", [(u["league_id"], u["season"], unsupported_reason(u["league_id"], u["season"], "injuries")) for u in injury_units(man)])
for lg, when in ((71, D.datetime(2027, 1, 28, tzinfo=D.timezone.utc)), (40, D.datetime(2026, 12, 26, tzinfo=D.timezone.utc)), (62, D.datetime(2027, 2, 1, tzinfo=D.timezone.utc))):
    print(lg, when.date(), provider_season(when, lg), technical_season(when, lg))
print(direct_league_id("英冠"), direct_league_id("法乙"), direct_league_id("巴甲"))
