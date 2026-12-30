"""用法：now.py <库>：这份库里竞彩认不出的队，逐支判一遍，写用时。只读。"""
import sqlite3, sys, time
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing.new_teams import recognise
uri = f"file:{sys.argv[1]}?mode=ro&immutable=1"
engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
with Session(engine) as s:
    t = time.time(); found = recognise(s); print("用时", round(time.time() - t, 2), "秒，", len(found), "支")
    for x in found.values(): print(x.team_id, x.league, x.name, x.reason, x.provider, x.number, x.borrowed_id, x.confirmed, [(w[0], w[1], w[4]) for w in x.witnesses])
