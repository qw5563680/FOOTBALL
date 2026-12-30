"""T277：大考的题目单改前改后各多少场、多出来的是哪些。只数题目，不算准不准。list277.py <库> <出口.json>；源码目录由 PYTHONPATH 给。"""
import collections, gc, json, sys, time
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.t164_replay import HOLDOUT_START, SELECTION_START
db, out = Path(sys.argv[1]), sys.argv[2]
end = utc("2026-12-10T00:59:00Z"); save = {}
for name, option in (("关", {}), ("开", {"date_late": True})):
    t = time.time(); corpus = history.load_corpus(db, with_absences=True, **option)
    for part, (since, until) in {"选参": (SELECTION_START, HOLDOUT_START), "留出": (HOLDOUT_START, end)}.items():
        rows = corpus.matches(since, until)
        save.setdefault(part, {})[name] = {r["match_id"]: [r["league"], str(r["kickoff_utc"]), list(r["member_ids"])] for r in rows}
        print(name, part, len(rows), "场", round(time.time() - t), "秒", flush=True)
    if option: print("改了时间的", corpus.__dict__.get("dated_late"), flush=True)
    del corpus, rows; gc.collect()
json.dump(save, open(out, "w", encoding="utf-8"), ensure_ascii=False)
for part, sides in save.items():
    a, b = sides["关"], sides["开"]
    more = collections.Counter(b[k][0] for k in b if k not in a); less = collections.Counter(a[k][0] for k in a if k not in b)
    print(part, "多出来", sum(more.values()), dict(more.most_common()), "没有了", sum(less.values()), dict(less.most_common()))
