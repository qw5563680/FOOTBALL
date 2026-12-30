"""T277：同一个库，照大考的写法在几个截点各读一遍，每个联赛读得到几场、几场有统计（分四档）、几场有教练、几场看得到首发或球员页。只数，不看准不准。
用法：count277.py <库> <关|开> <出口.json> <截点,截点,…>（截点写周一的日子，照大考取周一零点差一微秒）。源码目录由 PYTHONPATH 给。"""
import collections, json, resource, sys, time
from pathlib import Path
import pandas as pd
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check as H, history, t164_context
from zucai.predict.goal_pricing.t164_players import PlayerHistory
db, on, out, days = Path(sys.argv[1]), sys.argv[2] == "开", sys.argv[3], sys.argv[4].split(",")
option = {"date_late": True} if on else {}
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
def say(*a): print(*a, flush=True)
t = time.time(); corpus = history.load_corpus(db, with_absences=True, **option); say("读库", round(time.time() - t), "秒", rss(), "MB")
t = time.time(); players = PlayerHistory.read(db, with_absences=False, full_metrics=True, **option); say("读球员", round(time.time() - t), "秒", rss(), "MB")
venues = H.NeutralVenues.read(); save = {}
for day in days:
    cutoff = utc(day + "T00:00:00Z") - pd.Timedelta(microseconds=1); t = time.time()
    rows = t164_context.full_history(corpus, cutoff, neutral_venues=venues)
    seen = {r["match_id"] for r in players.snapshot_rows(rows, cutoff)}
    table = collections.defaultdict(collections.Counter)
    for r in rows:
        c = table[r["league"]]; c["场"] += 1; c["年" + str(r["kickoff_utc"].year)] += 1; c["档" + r["stat_tier"]] += 1
        c["教练"] += r["home_coach_id"] is not None and r["away_coach_id"] is not None; c["首发球员"] += r["match_id"] in seen
        c["缺阵"] += bool((r.get("home_absence") or {}).get("available_utc"))
    save[day] = dict(table=table, ids={r["match_id"]: [r["league"], str(r["kickoff_utc"]), r["stat_tier"], r["match_id"] in seen, r["home_coach_id"] is not None] for r in rows})
    say(day, len(rows), "场", {k: sum(c[k] for c in table.values()) for k in ("档xg", "档api", "档fd", "档none", "教练", "首发球员", "缺阵")}, "用了以后的", history.future_rows_used(rows, cutoff), round(time.time() - t), "秒", rss(), "MB")
json.dump(save, open(out, "w", encoding="utf-8"), ensure_ascii=False); say("完")
