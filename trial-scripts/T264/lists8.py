"""把附五那 8 场并进名单以后，体检第 9 项对这些条目怎么说。内存小库，只读，断网。用法：lists.py <仓库> <数据提交> <截点>（在带 T264 参考改法、名单换过的树里跑，PYTHONPATH=src）"""
import sys, time
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, "/".join(sys.argv[0].split("/")[:-1]) or ".")
from mini import build
from zucai.predict.goal_pricing import manual_lists
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing import t164_context
repo, sha, cutoff = sys.argv[1], sys.argv[2], pd.Timestamp(sys.argv[3])
engine = build(repo, sha)
with Session(engine) as session: corpus = HistoryCorpus(session); rounds = read_schedule_rounds(session)
zones = read_league_zones(); schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
venues = NeutralVenues.read(); view = t164_context.full_history(corpus, cutoff, neutral_venues=venues); official = corpus.official_results(cutoff, view)
census = manual_lists.TableCensus(official, zones, schedule.rounds, cutoff=cutoff)
report = manual_lists.inspect_hand_lists(view, [], zones, schedule.rounds, venues, cutoff, census=census)
for row in report["adjustments"]:
    print(row["outcome"], row["status"], {k: v for k, v in row.items() if k in ("league", "season", "match_id", "kind", "home", "away")})
