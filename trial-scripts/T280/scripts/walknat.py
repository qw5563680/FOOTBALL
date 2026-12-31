"""国家队的比赛单独学里面那一层，把每一场（训练的、当月考的）在当月 1 号那份模型里的底数、强弱存下来，给外面那一层用。只用 2025-08 以前。
用法：walknat.py <rows.pkl> <出口.pkl> <起月> <止月> <队宽,…>"""
import pickle, sys, time
import numpy as np, pandas as pd
from zucai.predict.goal_pricing import model as B
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.version_parameters import read_version_parameters
src, out, first, last, widths = sys.argv[1:6]; assert last < "2025-08"
rows, added, own = pickle.load(open(src, "rb")); base = read_version_parameters("t164-pre").parameters; t0 = time.time(); answer = {}
ids = [r["match_id"] for r in rows]; assert len(set(ids)) == len(ids); print(len(rows), "场", len(added), "场是新加的", flush=True)
for at in pd.date_range(first, last, freq="MS", tz="UTC"):
    end = at + pd.DateOffset(months=1); past = [i for i, r in enumerate(rows) if r["available_utc"] < at]; todo = [i for i, r in enumerate(rows) if at <= r["kickoff_utc"] < end and ids[i] not in added]
    data = B.prepare([rows[i] for i in past], at); keep = [i for i in past if ids[i] not in added]
    for width in map(float, widths.split(",")):
        p = B.LevelParameters(half_life_days=base.half_life_days, mix=base.mix, shrink=width, season_discount=1.0, coach_discount=1.0, level_sd=0.5, home_sd=0.1, open_sd=0.1); m = B.fit(data, at, p); values = [_current_baseline(m, rows[i]) for i in keep + todo]
        answer[width, f"{at:%Y-%m}"] = dict(ids=[ids[i] for i in keep + todo], new=len(todo), level=np.array([v[0] for v in values]), base=np.array([v[1] for v in values]), strength=np.array([v[2] for v in values]), offset=np.array([v[3] for v in values]), shape=(m.dispersion, m.rho))
    pickle.dump(answer, open(out, "wb")); print(at.date(), len(past), len(keep), len(todo), {w: round(answer[w, f"{at:%Y-%m}"]["shape"][0], 3) for w in map(float, widths.split(","))}, round(time.time() - t0), flush=True)
print("完")
