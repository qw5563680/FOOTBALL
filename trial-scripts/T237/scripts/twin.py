"""不靠程序自己的定义，另找「一支队记成两支」：同一支队 3 小时内有两行、对手却是两个队号 → 两个队号多半是一支。只读。"""
import collections,sqlite3,sys,pathlib
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True)
name=dict(db.execute("select id,name from teams")); H=float(sys.argv[2]) if len(sys.argv)>2 else 3
from datetime import datetime
def ts(k): return datetime.fromisoformat(k.replace("Z","+00:00")).timestamp()
res=dict((m,(h,a)) for m,h,a in db.execute("select match_id,home_goals,away_goals from results"))
per=collections.defaultdict(list)
for m,l,k,h,a,s in db.execute("select match_id,league,kickoff_utc,home_team_id,away_team_id,status from matches"):
    if not k: continue
    t=ts(k); per[h].append((t,m,l,a,1)); per[a].append((t,m,l,h,0))
pair=collections.defaultdict(list); clash=0
for tid,g in per.items():
    g.sort()
    for i,x in enumerate(g):
        for y in g[i+1:]:
            if y[0]-x[0]>H*3600: break
            if x[3]==y[3]: continue
            pair[tuple(sorted((x[3],y[3])))].append((x,y,tid))
print("3 小时内同一支队对上两个不同对手的队号对：",len(pair))
rows=[]
for (a,b),v in pair.items():
    src=collections.Counter((x[1].split(":")[0]+"/"+y[1].split(":")[0]) for x,y,_ in v); lg=collections.Counter(x[2]+("" if x[2]==y[2] else "/"+y[2]) for x,y,_ in v)
    same=sum(res.get(x[1])==res.get(y[1]) and res.get(x[1]) is not None for x,y,_ in v)
    rows.append((len(v),same,name.get(a),name.get(b),dict(lg),dict(src),v[0][0][1],v[0][1][1]))
rows.sort(key=lambda r:-r[0])
for r in rows[:70]: print(r)
