"""自动认出来的升降级附加赛，和 T229 那 162 场（177 个编号）对一对。只读，断网。
用法：try_marks.py <库> <match_rounds.jsonl> <177 个编号> <po162.json> <截点>"""
import collections, json, sqlite3, sys, time
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, known_schedule, promotion_playoffs as pp
db, rounds_path, ids_path, po_path, cut = sys.argv[1:6]; cut = utc(cut); t0 = time.time()
def rounds(session):
    out = known_schedule._index_rounds(session)
    for line in open(rounds_path, encoding="utf-8"):
        r = json.loads(line); label = r[3]
        if not label: continue
        if r[1] == "fdorg": label = known_schedule.fdorg_round(label, r[4])
        out.setdefault(r[0], label)
    return out
pp.read_schedule_rounds = rounds
engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True))
with Session(engine) as session:
    c = object.__new__(history.HistoryCorpus)
    fixtures = history._read_fixtures(session); names = dict(session.execute(history.select(history.Team.id, history.Team.name)).all())
    for f in fixtures.values():
        for s in ("home", "away"): f[s] = names[f[f"{s}_id"]]
    c._fixtures, c._links = fixtures, history._read_links(session, fixtures)
    c._results = history._read_results(session, fixtures, c._links); c.awarded = ()
    c._playoffs = pp.PromotionPlayoffs.read(session); print("读完", round(time.time() - t0), "秒", len(c._playoffs.late_rounds), "个编号带附加赛标签，手写", len(c._playoffs.listed))
    t1 = time.time(); rows = c._published_results(cut)[0]; print(len(rows), "场", round(time.time() - t1, 1), "秒")
    t1 = time.time(); c._playoffs.mark(rows); print("标记一遍", round(time.time() - t1, 2), "秒")
want = set(open(ids_path).read().split()); po = json.load(open(po_path, encoding="utf-8"))
hit = [r for r in rows if r.get("promotion_playoff")]
print("自动认出", len(hit), dict(collections.Counter(r["league"] for r in hit)))
extra = [r for r in hit if want.isdisjoint(r["member_ids"])]
print("名单以外", len(extra)); [print("   ", r["match_id"], r["league"], str(r["kickoff_utc"])[:10], r["home"], r["away"]) for r in extra[:60]]
got = {k for r in hit for k in r["member_ids"]}; all_ids = {k for r in rows for k in r["member_ids"]}
miss = [r for r in po if not (set(r["ids"]) & got)]
print("162 场里没认出", len(miss))
for r in miss: print("   ", r["league"], r["kickoff"][:10], r["teams"], r["ids"], r["labels"], "在训练里" if set(r["ids"]) & all_ids else "不在训练里")
