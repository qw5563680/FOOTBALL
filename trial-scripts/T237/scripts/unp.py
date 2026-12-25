"""竞彩的每一场（踢完的）：同赛事别的来源 36 小时内有没有哪一场「一队相同、另一队不同」（那才是认错的样子）。"""
import sqlite3,sys,collections
from datetime import datetime
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1",uri=True); ts=lambda k: datetime.fromisoformat(k.replace("Z","+00:00")).timestamp(); n=dict(db.execute("select id,name from teams"))
R=list(db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,counterpart_id,status from matches")); by=collections.defaultdict(list)
for r in R: by[r[2]].append((ts(r[5]),r))
for l in by: by[l].sort(key=lambda x:x[0])
import bisect
c=collections.Counter(); bad=[]
for l,g in by.items():
    T=[x[0] for x in g]
    for t,r in g:
        if r[1]!="jc" or r[7]!="finished": continue
        near=[x[1] for x in g[bisect.bisect_left(T,t-36*3600):bisect.bisect_right(T,t+36*3600)] if x[1][1]!="jc"]
        if any(x[3:5]==r[3:5] for x in near): c["别的来源有同一场"]+=1; continue
        half=[x for x in near if len({x[3],x[4]}&{r[3],r[4]})==1 and x[7]!="cancelled"]
        c["一队相同、另一队不同" if half else "别的来源没有单独一行"]+=1
        if half: bad.append((l,r[0],n[r[3]],n[r[4]],r[5][:16],[(x[0],n[x[3]],n[x[4]],x[5][:16]) for x in half[:2]]))
print(dict(c),len(bad)); [print(b) for b in bad[:30]]
