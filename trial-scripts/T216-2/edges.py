"""只读、断网：每一场的两边，「杯赛进度」「下一场」各是什么。哪份程序由 PYTHONPATH 定。
用法：edges.py <mini.py 所在目录> <仓库> <数据提交> <截点> <从哪天起> <出口.json>"""
import collections, json, sys, time
sys.path.append(sys.argv[1])
import mini
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.t164_context import DailySchedule
repo, sha, cutoff, since, out = sys.argv[2], sys.argv[3], utc(sys.argv[4]), utc(sys.argv[5]), sys.argv[6]
t = time.time(); engine = mini.build(repo, sha)
with Session(engine) as session:
    corpus = HistoryCorpus(session); rounds = ks.read_schedule_rounds(session)
    names = dict(session.connection().exec_driver_sql("select id, name from teams").all())
    todo = [r[0] for r in session.connection().exec_driver_sql("select match_id from matches where source='jc' and status='scheduled'").all()]
print("小库＋历史", round(time.time() - t), "秒", flush=True)
rows, zones, fixtures = corpus._known_results(cutoff), read_league_zones(), corpus._fixtures
t = time.time(); schedule = ks.MotivationSchedule(fixtures, zones, rounds, full_profile=True); cups = ks.CupResultHistory(rows, schedule)
result = {}; tally = collections.Counter()
for row in rows:
    if row["kickoff_utc"] < since: continue
    for side in ("home", "away"):
        c = cups.context(row, side, row["kickoff_utc"]); n = schedule.next_match(row, side, row["kickoff_utc"])
        result[f"{row['match_id']}|{side}"] = [c["europe"], c["domestic_cup"], n and n["match_id"], row["league"], str(row["kickoff_utc"])[:10], names[row[f"{side}_id"]]]
        tally["欧战", c["europe"]] += 1; tally["杯赛", c["domestic_cup"]] += 1
print("数", len(result), round(time.time() - t), "秒", dict(tally), flush=True)
t = time.time(); daily = DailySchedule(fixtures, zones, rounds, cutoff=cutoff, full_profile=True); now = ks.CupResultHistory(rows, daily)
today = {}
for key in todo:
    row = corpus.fixture(key)
    for side in ("home", "away"):
        c = now.context(row, side, cutoff); n = daily.next_match(row, side, cutoff)
        today[f"{key}|{side}"] = [c["europe"], c["domestic_cup"], n and n["match_id"], row["league"], str(row["kickoff_utc"])[:10], names[row[f"{side}_id"]]]
print("要踢的", len(today), round(time.time() - t), "秒")
json.dump(dict(edges=result, today=today), open(out, "w", encoding="utf-8"), ensure_ascii=False)
