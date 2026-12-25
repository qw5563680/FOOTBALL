"""反过来查：同一个队号两场真比赛离得太近（<44 小时）→ 可能两支不同的队被当成了一支。只读。"""
import collections,sqlite3,sys,pathlib
from datetime import datetime
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); lim=float(sys.argv[2]); name=dict(db.execute("select id,name from teams"))
ts=lambda k: datetime.fromisoformat(k.replace("Z","+00:00")).timestamp()
fin={m for m,in db.execute("select match_id from results")}; per=collections.defaultdict(list)
for m,l,k,h,a,s in db.execute("select match_id,league,kickoff_utc,home_team_id,away_team_id,status from matches"):
    if m in fin and s=="finished": per[h].append((ts(k),l,m,a)); per[a].append((ts(k),l,m,h))
bad=collections.defaultdict(list)
for t,g in per.items():
    g.sort()
    for x,y in zip(g,g[1:]):
        if y[3]==x[3] and y[0]-x[0]<30*3600: continue      # 同一对手、一天内：同一场两行
        if 0<=(y[0]-x[0])/3600<lim: bad[t].append((round((y[0]-x[0])/3600,1),x[1],x[2],name[x[3]],y[1],y[2],name[y[3]]))
print("不到",lim,"小时的：",len(bad),"支",sum(map(len,bad.values())),"对")
c=collections.Counter(tuple(sorted({v[1],v[4]})) for g in bad.values() for v in g); print(c.most_common(40))
for t,g in sorted(bad.items(),key=lambda x:min(v[0] for v in x[1]))[:int(sys.argv[3])]: print(name[t],g[:3])
