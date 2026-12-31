"""run_backfill.py <库>：在真存档还原出来的库旁边，把老页里的裁判名字读一遍。只读公开的附件，不问体育接口。"""
import json, logging, sys, time, resource
from pathlib import Path
logging.basicConfig(level=logging.INFO, format="%(message)s")
from zucai.artifact_github import OriginalsStore
from zucai.referee_backfill import backfill_referees
from zucai.referees import read_referees
db = Path(sys.argv[1]); store = OriginalsStore(token="", repository="qw5563680/FOOTBALL") if len(sys.argv) < 3 else None
for turn in (1, 2):
    t = time.time(); r = backfill_referees(db, store=store); print(turn, r, round(time.time() - t, 1), "秒", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB", flush=True)
names = read_referees(db.parent / "state/audit"); print("有名字的比赛", len(names), "两种以上写法", sum(len(v) > 1 for v in names.values()))
