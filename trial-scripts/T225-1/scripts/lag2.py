"""#626：官方两周都比咱们快、又是同一支队，第二周会不会冤枉。拿 12-21 的库造：周五 09:00（UTC）取表，取表前 <慢> 小时内踢完的咱们还没有。"""
import sys, pickle
from bisect import bisect_right
from collections import Counter
from datetime import timedelta
from pathlib import Path
import pandas as pd
from zucai.predict.base import utc
from zucai.standings_weekly import model_tables
db = Path(sys.argv[1]); tables, names, _ = model_tables(db, utc("2026-12-21T00:00Z")); print("建好表", flush=True)
V = lambda c: (c.played, c.points, c.scored, c.conceded)
for slow in (24, 48):
    lag = timedelta(hours=slow); cases = Counter(); wrong = Counter(); show = []; fixed = Counter(); weeks = set(); bad_weeks = set()
    for key, (stamps, states) in tables._checkpoints.items():
        at = [s[0] for s in stamps]
        for t0 in pd.date_range("2025-08-01T09:00Z", "2026-12-11T09:00Z", freq="7D"):
            t1 = t0 + timedelta(days=7)
            a0, b0 = bisect_right(at, t0) - 1, bisect_right(at, t0 - lag) - 1; a1, b1 = bisect_right(at, t1) - 1, bisect_right(at, t1 - lag) - 1
            if min(a0, b0, a1, b1) < 0 or not all(states[i] for i in (a0, b0, a1, b1)): continue
            row = [{c.team: V(c) for c in states[i]} for i in (a0, b0, a1, b1)]
            for team in row[0]:
                if row[0][team] == row[1].get(team) or row[2].get(team) == row[3].get(team): continue
                cases[key[0]] += 1; weeks.add((key, t0)); first = row[0][team]
                seen = any(states[i] and any(V(c) == first for c in states[i]) for i in range(len(at)) if t0 < at[i] <= t1 - lag)
                force = seen or any(V(c) == first for c in states[a0])
                if not seen: wrong[key[0]] += 1; bad_weeks.add((key, t0)); show.append((key, str(t0.date()), names.get(team)))
                if not force: fixed[key[0]] += 1
    print(f"慢 {slow} 小时：同一支队连着两周都慢 {sum(cases.values())} 队次（{dict(cases.most_common())}），{len(weeks)} 个联赛周；照 #626 的写法会冤枉 {sum(wrong.values())} 队次、{len(bad_weeks)} 个联赛周（{dict(wrong)}）；把取表那一刻正用着的那张也算上，剩 {sum(fixed.values())}")
    for s in show[:12]: print("   ", s)
