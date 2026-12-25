"""全库：同一个赛事、开球差 36 小时以内、不同来源的两场踢完的比赛，「一队相同、另一队不同」的有几对（认错队、记成两份、日期错都会在这里露出来）。只读。"""
import sqlite3,sys,collections,bisect,json
from datetime import datetime
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1",uri=True); ts=lambda k: datetime.fromisoformat(k.replace("Z","+00:00")).timestamp(); n=dict(db.execute("select id,name from teams"))
tmp=lambda i: n[i].startswith(("apif:","fdorg:","fd:","jc:"))
by=collections.defaultdict(list)
for r in db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches where status='finished'"):
    for x in (r[3],r[4]): by[r[2],x].append((ts(r[5]),r))
c=collections.Counter(); bad={}
for (l,x),g in by.items():
    if len({r[1] for _,r in g})<2: continue
    g.sort(key=lambda z:z[0]); T=[z[0] for z in g]
    for i,(t,r) in enumerate(g):
        for u,s in g[i+1:bisect.bisect_right(T,t+36*3600)]:
            if s[1]==r[1]: continue
            k=tuple(sorted((r[0],s[0])))
            if {r[3],r[4]}=={s[3],s[4]}: c["同一场"]+= (k not in bad); bad.setdefault(k,None); continue
            o1=r[4] if r[3]==x else r[3]; o2=s[4] if s[3]==x else s[3]
            kind="另一队有一边是临时身份" if tmp(o1) or tmp(o2) else "两边都是正式球队"
            if k not in bad: bad[k]=(kind,l,n[x],(r[0],n[o1],r[5][:16]),(s[0],n[o2],s[5][:16])); c[kind]+=1
print({k:(v//1 if k!="同一场" else v) for k,v in c.items()})
B=[v for v in bad.values() if v]; P=collections.Counter()
for v in B:
    if v[0]=="两边都是正式球队": P[(v[1],tuple(sorted((v[3][1],v[4][1]))))]+=1
print("两边都是正式球队：按（赛事、另一队是哪两支）",len(P)); [print("  ",k,m) for k,m in P.most_common(25)]
[print(v) for v in B if v[0]!="两边都是正式球队"][:0]
Q=collections.Counter((v[1],)+tuple(sorted((v[3][1],v[4][1]))) for v in B if v[0]!="两边都是正式球队"); print("有一边是临时身份",len(Q)); [print("  ",k,m) for k,m in Q.most_common(20)]
json.dump(B,open(sys.argv[2],"w"),ensure_ascii=False)
