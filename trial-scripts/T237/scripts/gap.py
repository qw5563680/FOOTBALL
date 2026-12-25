"""同一联赛同一季：football-data（或竞彩、fdorg）有这支队的行、接口也有这联赛这一季，可接口那边没有这支队 → 可能是没对上的名字。只读。"""
import collections,sqlite3,sys,pathlib
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True)
name=dict(db.execute("select id,name from teams")); print([r[1] for r in db.execute("pragma table_info(matches)")])
from datetime import datetime,timedelta
S=collections.defaultdict(lambda:collections.defaultdict(collections.Counter)); tot=collections.Counter()
for m,l,k,h,a,s in db.execute("select match_id,league,kickoff_utc,home_team_id,away_team_id,status from matches"):
    src=m.split(":")[0]; ym=k[:7]; tot[src]+=1
    for t in (h,a): S[l][src][t]+=1
print(tot)
out=[]
for l,d in S.items():
    A=d.get("apif",{})
    for src in d:
        if src=="apif" or not A: continue
        for t,n in d[src].items():
            if t not in A: out.append((n,l,src,t,name[t]))
out.sort(reverse=True); print("别的来源有、接口在同一赛事里从来没有的队：",len(out))
c=collections.Counter((l,s) for _,l,s,_,_ in out); print(c.most_common(60))
for r in out[:80]: print(r)
