"""半全场：给定全场比分，半场怎么样——现在是「每个球各自按同一个比例落在上半场」，和真的差多少。只用 2025-08-01 以前开球的场。
用法：python -B halves.py <zucai.db>"""
import sys,sqlite3,collections,math,time
import numpy as np
t0=time.time(); db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
R=db.execute("select m.league,m.kickoff_utc,r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals,m.home_team_id,m.away_team_id from matches m join results r on r.match_id=m.match_id where m.status='finished' and r.ht_home_goals is not null and m.kickoff_utc<'2025-08-01' order by m.kickoff_utc").fetchall()
R=[r for r in R if r[4]<=r[2] and r[5]<=r[3]]; print('场',len(R),R[0][1][:10])
seen=set(); Q=[]
for r in R:
    k=(r[1][:10],r[6],r[7])
    if k in seen: continue
    seen.add(k); Q.append(r)
print('去掉同一天同两队的',len(Q)); tr=[r for r in Q if r[1]<'2024-08-01']; te=[r for r in Q if r[1]>='2024-08-01']
S=collections.defaultdict(lambda:[0,0])
for r in tr: S[r[0]][0]+=r[4]+r[5]; S[r[0]][1]+=r[2]+r[3]
g0=sum(v[0] for v in S.values())/sum(v[1] for v in S.values()); share=lambda l:(S[l][0]+500*g0)/(S[l][1]+500) if l in S else g0
print('上半场占比',round(g0,4))
sg=lambda a,b:0 if a>b else 1 if a==b else 2
def thin(i,j,p):
    A=[math.comb(i,a)*p**a*(1-p)**(i-a) for a in range(i+1)]; B=[math.comb(j,b)*p**b*(1-p)**(j-b) for b in range(j+1)]; o=[0.]*3
    for a,x in enumerate(A):
        for b,y in enumerate(B): o[sg(a,b)]+=x*y
    return o
C=collections.defaultdict(lambda:[0.]*3); E=collections.defaultdict(lambda:[0.]*3)
for r in tr:
    k=(min(r[2],6),min(r[3],6)); C[k][sg(r[4],r[5])]+=1
    for z,v in enumerate(thin(r[2],r[3],share(r[0]))): E[k][z]+=v
l0=l1=0; n=0
for r in te:
    k=(min(r[2],6),min(r[3],6)); z=sg(r[4],r[5]); q=thin(r[2],r[3],share(r[0]))
    # 改法：把「各自独立」的几率按比分乘一个倍数（真的／算的，往 1 收，等于先见过 200 场），再归一
    m=[(C[k][u]+200*E[k][u]/max(sum(E[k]),1e-9) )/(E[k][u]+200*E[k][u]/max(sum(E[k]),1e-9)+1e-12) if sum(E[k]) else 1 for u in range(3)]
    p=[a*b for a,b in zip(q,m)]; s=sum(p); p=[v/s for v in p]
    l0-=math.log(max(q[z],1e-9)); l1-=math.log(max(p[z],1e-9)); n+=1
print('给定全场比分，半场胜平负的损失：现在',round(l0/n,5),'改',round(l1/n,5),'差',round((l1-l0)/n,5),'场',n)
for k in [(1,0),(0,1),(1,1),(2,0),(0,2),(2,1),(1,2),(2,2),(3,0),(3,1),(1,3),(3,2)]:
    c=sum(C[k]); print(k,int(c),'真',[round(v/c,3) for v in C[k]],'算',[round(v/c,3) for v in E[k]])
# 全场是平局时，半场也是平局多不多
print(round(time.time()-t0),'秒')
