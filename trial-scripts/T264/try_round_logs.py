"""每次读历史多读一遍轮次：两处轮次对不上的有几条（每条打一行日志）、要多久。只读，断网。"""
import collections, json, sqlite3, sys, time
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing import known_schedule as k
db, path = sys.argv[1:3]
engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True))
with Session(engine) as s:
    t = time.time(); rounds = k._index_rounds(s); print("比赛清单里的轮次", len(rounds), round(time.time() - t, 1), "秒")
t = time.time(); diff = collections.Counter(); show = []
for line in open(path, encoding="utf-8"):
    r = json.loads(line); label = r[3]
    if not label: continue
    if r[1] == "fdorg": label = k.fdorg_round(label, r[4])
    old = rounds.setdefault(r[0], label)
    if old != label: diff[r[1]] += 1; show.append((r[0], old, label))
print("对不上", diff, round(time.time() - t, 1), "秒；一共", len(rounds)); print(show[:8])
