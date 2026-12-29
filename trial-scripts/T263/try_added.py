"""体检新加那一节，在真库上按年数一遍；另记每个月初拟合多久。只读，断网。用法：try_added.py <库> <截点> <月,…>"""
import json, sys, time, resource
from pathlib import Path
t0 = time.time()
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_inputs
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
rss = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
db, cutoff = Path(sys.argv[1]), utc(sys.argv[2])
corpus = load_corpus(db, with_absences=False); print("corpus", round(time.time() - t0), "秒", rss(), "MB", flush=True)
t = time.time(); players = PlayerHistory.read(db, with_absences=False, full_metrics=True); print("players", round(time.time() - t), "秒", rss(), "MB", flush=True)
t = time.time(); rows = corpus.view(cutoff, with_schedule=False, extended_technical=True, metric_profile=FULL_METRIC_PROFILE); print("view", len(rows), round(time.time() - t), "秒", rss(), "MB", flush=True)
pitch = PitchHistory(corpus, players)
t = time.time(); added = health_inputs.added_inputs(pitch, rows, cutoff); print("那一节", round(time.time() - t, 1), "秒", rss(), "MB", flush=True)
for year, counts in sorted(added["years"].items()): print(year, dict(counts))
print(added["month_utc"], added["on_pitch"])
for m in sys.argv[3].split(","):
    at = utc(m + "-01T00:00:00Z"); known = [r for r in rows if r["available_utc"] < at]
    t = time.time(); s = pitch.scores(at, known); print(m, len(known), "场，分数", round(time.time() - t, 1), "秒", s.receipt, "录像裁判的赛事", len(s.video_leagues), rss(), "MB", flush=True)
