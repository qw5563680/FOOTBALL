"""库的副本上照每天那条链和全量并队走一遍（断网）。用法：merge.py <库的副本> <班号>，在装好名单的仓库副本里跑"""
import sys, time, logging
from pathlib import Path
from zucai.stats_identity import reconcile_fd_aliases
from zucai.sources.apif_reconcile import reconcile
from zucai.sources.jc_identity import reconcile as reconcile_jc
logging.basicConfig(level=logging.WARNING); target, run = Path(sys.argv[1]), sys.argv[2]
def short(x): return {k: v for k, v in x.items() if isinstance(v, (int, str, float, bool)) or v is None} if isinstance(x, dict) else str(x)[:300]
for name, step in (("改名", reconcile_fd_aliases), ("接口并队", reconcile), ("竞彩并队", reconcile_jc)):
    t = time.time()
    try: print(name, short(step(target, run)), round(time.time() - t), "秒", flush=True)
    except Exception as exc: print(name, "没成", type(exc).__name__, str(exc)[:300], flush=True)
