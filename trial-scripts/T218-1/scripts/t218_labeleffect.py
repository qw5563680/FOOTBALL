# 补上 124 场轮次前后，新模型每个训练边（2023 年起）读到的「杯赛进程」「下一场」变不变
# t218_labeleffect.py <root> <原库> <补过轮次的库> <截点>
import sys, time
from collections import Counter
root, db, db2, cut = sys.argv[1:5]
sys.path.insert(0, root + "/src")
t = time.time()
import pandas as pd
from pathlib import Path
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import history, t164_context, health_check as hc
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, CupResultHistory, read_schedule_rounds
def rounds(p):
    e = hc._read_session(Path(p))
    try:
        with Session(e) as s: return read_schedule_rounds(s)
    finally: e.dispose()
r1, r2 = rounds(db), rounds(db2)
print("轮次条数", len(r1), len(r2), "多出", len(set(r2) - set(r1)), "写法变", sum(r1[k] != r2.get(k) for k in r1))
corpus = history.load_corpus(Path(db), with_absences=True)
zones = hc.read_league_zones()
rows = t164_context.full_history(corpus, pd.Timestamp(cut), neutral_venues=hc.NeutralVenues.read())
use = [r for r in rows if pd.Timestamp(r["kickoff_utc"]) >= pd.Timestamp("2023-01-01", tz="UTC")]
res = []
for rr in (r1, r2):
    s = MotivationSchedule(corpus._fixtures, zones, rr, full_profile=True); h = CupResultHistory(rows, s)
    out = []
    for r in use:
        k = pd.Timestamp(r["kickoff_utc"])
        for side in ("home", "away"):
            c = h.context(r, side, k); n = s.next_match(r, side, k)
            out.append((c["europe"], c["domestic_cup"], n and (n["match_id"], n["proof"], n["kind"])))
    res.append(out); print("一遍", len(out), round(time.time() - t, 1), "秒", flush=True)
d = [i for i, (a, b) in enumerate(zip(*res)) if a != b]
print("变了的边", len(d)); by = Counter()
for i in d: by[(use[i // 2]["league"], str(use[i // 2]["kickoff_utc"])[:4], str(res[0][i]), str(res[1][i]))] += 1
[print(k, n) for k, n in by.most_common(20)]
