"""T259：大考留出那一段，截点以前真有名单的几场、后来才有的几场，按月、按赛事数。只读，断网；不出预测、不看对错。
用法：count_later.py <库> <从哪天起> <到哪天>     （在带参考改法的树里跑，PYTHONPATH=src）"""
import collections, sys, time
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE as FULL
from zucai.predict.goal_pricing.replay import _read_session
db, start, stop = Path(sys.argv[1]), utc(sys.argv[2] + "T00:00:00Z"), utc(sys.argv[3] + "T00:00:00Z")
t = time.time(); corpus = load_corpus(db, with_absences=True); engine = _read_session(db)
with Session(engine) as session: archive = AbsenceHistory.read(session, root=db.parent, with_players=True).full
engine.dispose(); print("读完", round(time.time() - t), "秒", flush=True)
rows = corpus.matches(start, stop); months, leagues, sources, gone = (collections.defaultdict(collections.Counter) for _ in range(4)); people = collections.Counter()
t = time.time(); weeks = collections.defaultdict(list)
for row in rows:
    day = row["kickoff_utc"].normalize(); weeks[day - pd.Timedelta(days=day.weekday())].append(row)
for monday, batch in sorted(weeks.items()):
    targets = corpus.target_absences(monday + pd.Timedelta(nanoseconds=1), corpus.targets(monday, batch, history=[], metric_profile=FULL), absence_mode="cutoff", metric_profile=FULL)
    for row in targets:
        month = f"{row['kickoff_utc']:%Y-%m}"; seen = any((row.get(f"{s}_absence") or {}).get("listed") for s in ("home", "away")); kind = "截点前就有"
        if not seen:
            ids, cells = archive.later_players(row, monday); found = any(x is not None for x in ids); kind = "后来才有" if found else "一直没有"
            if found:
                src = next(cells[f"{s}_absence"]["source"] for s in ("home", "away") if cells[f"{s}_absence"]["listed"]); sources[month][src] += 1; people["人"] += sum(len(x or ()) for x in ids); people["队次"] += sum(x is not None for x in ids)
        months[month][kind] += 1; leagues[row["league"]][kind] += 1
print("比赛", len(rows), "用时", round(time.time() - t), "秒", dict(people))
for m in sorted(months): print(m, dict(months[m]), dict(sources[m]))
total = collections.Counter(); [total.update(c) for c in months.values()]; print("合计", dict(total))
for l, c in sorted(leagues.items(), key=lambda x: -x[1]["后来才有"])[:30]: print(l, dict(c))
print("后来也没有的赛事", len([l for l, c in leagues.items() if not c["后来才有"] and not c["截点前就有"]]))
