import sys, time
from pathlib import Path
import pandas as pd
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.replay import Replay
corpus = load_corpus(Path(sys.argv[1])); p = _load_parameters(DEFAULT_PARAMS); p = p[0] if isinstance(p, tuple) else p
v = {f: getattr(p, f) for f in ("half_life_days", "mix", "shrink", "season_discount", "coach_discount")}
at = pd.Timestamp("2025-07-01T00:00:00Z"); data, _, _ = Replay(corpus).prepared(at, [])
for name, q in (("五个", p), ("分层", M.LevelParameters(**v, home_sd=0, open_sd=0)), ("分层＋主场", M.LevelParameters(**v, open_sd=0)), ("三样", M.LevelParameters(**v))):
    spent = []
    for _ in range(3): t = time.time(); M.fit(data, at, q); spent.append(round(time.time() - t, 2))
    print(name, spent, flush=True)
