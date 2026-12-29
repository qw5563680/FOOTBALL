"""每个月 1 号（北京以外一律 UTC）用当时已经知道的比赛重学一遍底数（各队长期强弱），再给到那个月底为止的全部比赛算底子。
只用 2025-07-28 以前的比赛。用法：base_q.py <库> <输出> <月份…>；先做每季头一个月，再补别的月。"""
import gc, os, pickle, resource, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from threadpoolctl import threadpool_limits
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_context as C, t157_model as T7
from zucai.predict.goal_pricing.history import load_corpus, FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.model import LevelParameters, Parameters
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
db, out = Path(sys.argv[1]), sys.argv[2]; t = time.time(); last = utc("2025-07-28T00:00:00Z")
corpus = load_corpus(db, with_absences=True); venues = NeutralVenues.read(); final = C.full_history(corpus, last, neutral_venues=venues, captured_training_only=False)
print("读", round(time.time() - t), len(final), flush=True); ids = np.array([r["match_id"] for r in final])
ko = np.array([pd.Timestamp(r["kickoff_utc"]).tz_convert(None) for r in final], dtype="datetime64[ns]"); res = pickle.load(open(out, "rb")) if os.path.exists(out) else {"ids": ids}; assert (res["ids"] == ids).all()
every = pd.date_range("2023-01-01", "2025-07-01", freq="MS"); months = [utc(str(m)[:10] + "T00:00:00Z") for m in sorted(every, key=lambda m: (m.month % 3 != 1, m))]
def rates(baseline, rows):
    r = [T7._current_baseline(baseline, row) for row in rows]; return [np.asarray([x[i] for x in r], dtype=float).ravel() for i in (1, 2, 3)]
with threadpool_limits(limits=1):
    for M in months:
        if str(M)[:10] in res: continue
        t = time.time(); history = C.full_history(corpus, M, neutral_venues=venues, captured_training_only=False)
        earned = TechnicalFormHistory(history, corpus, earned_models={}, metric_profile=FULL_METRIC_PROFILE).earned_at(M)
        base, _ = C.fit_pair(history, M, LevelParameters(half_life_days=730), earned=earned)
        upto = int((ko < np.datetime64((M + pd.offsets.MonthBegin(3 if M.month % 3 == 1 else 1)).tz_convert(None))).sum())  # 季初那几份给到季末
        order = np.argsort(ko, kind="stable")[:upto]; b, s, o = rates(base, [final[i] for i in order])
        res[str(M)[:10]] = dict(order=order.astype(np.int32), base=b.astype(np.float32), strength=s.astype(np.float32), offset=o.astype(np.float32), spread=(base.dispersion, base.rho), known=len(history), seen=len(earned) if hasattr(earned, "__len__") else None)
        pickle.dump(base, open(out.replace(".pkl", f"_{str(M)[:10]}.model"), "wb")); pickle.dump(res, open(out + ".tmp", "wb")); os.replace(out + ".tmp", out); print(str(M)[:10], len(history), upto, "有技术数据", res[str(M)[:10]]["seen"], "拉开", round(base.dispersion, 3), round(time.time() - t), "秒", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, flush=True); del history, earned, base; gc.collect()
