"""T277：不开这个开关的时候，读出来的老比赛改前改后一个字不差。same277.py <库> <截点,…>；源码目录由 PYTHONPATH 给，出每个截点的指纹。"""
import gc, hashlib, sys, time
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_players import PlayerHistory
def mark(value): return hashlib.sha256(repr(value).encode()).hexdigest()[:20]
db = Path(sys.argv[1]); t = time.time()
corpus = history.load_corpus(db, with_absences=True)
print("关联", len(corpus._links), mark(corpus._links), "赛果", len(corpus._results), mark(corpus._results.to_dict("records")), mark(sorted(corpus._results.attrs)), round(time.time() - t), "秒", flush=True)
for at in (utc(day + "T00:00:00Z") for day in sys.argv[2].split(",")):
    rows = corpus.view(at); print(at.date(), "每天那套读法", len(rows), mark(rows), round(time.time() - t), "秒", flush=True)
    rows = corpus.view(at, extended_technical=True, metric_profile=FULL_METRIC_PROFILE); print(at.date(), "新模型的读法", len(rows), mark(rows), round(time.time() - t), "秒", flush=True)
    del rows; gc.collect()
del corpus; gc.collect()
for full in (False, True):
    players = PlayerHistory.read(db, full_metrics=full)
    print("球员", "全的" if full else "老的", len(players._records), mark(players._source_links), mark(sorted(players._player_available.items())), round(time.time() - t), "秒", flush=True)
    del players; gc.collect()
