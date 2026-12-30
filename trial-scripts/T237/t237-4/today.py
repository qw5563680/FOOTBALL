"""用法：today.py <放着 mini.py 的目录> <仓库> <数据提交>：拿数据分支的一次提交拼小库，看今天会认谁。只读。"""
import sys, time
from collections import Counter
sys.path.insert(0, sys.argv[1])
import mini
from sqlalchemy.orm import Session
from zucai.predict.goal_pricing.new_teams import recognise
engine = mini.build(sys.argv[2], sys.argv[3])
with Session(engine) as s:
    t = time.time(); found = recognise(s); print("用时", round(time.time() - t, 2), "秒，", len(found), "支", Counter(x.reason or ("正式认" if x.confirmed else "先认") for x in found.values()))
    for x in found.values():
        if x.reason not in ("国家队赛事，照老规矩请批",): print(x.team_id, x.league, x.name, x.reason, x.provider, x.number, x.borrowed_id, x.confirmed, [(w.match_id, w.provider_match_id, str(w.kickoff)[:16], w.score, w.provider_score) for w in x.witnesses])
