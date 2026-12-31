"""「已经不在这支队」有三种认法，各能多猜对几个。只读，断网；2025-08-01 以前开球的场；没用缺阵名单。
甲＝最后一次在这队名单里以后，有一条开球前就知道的转出（从这队的编号转去别处），没有再转回来。
乙＝最后一次在这队名单里以后，最近一条转会把他转去了别的队（不管从哪转的；转出队空着的也算）。
丙＝最后一次在这队名单里以后，又进过别的俱乐部的名单（只看俱乐部的比赛）。
用法：python -I -B left4.py <主干 src> <目录（xi.pkl、mv.pkl、mins.pkl）> <出口.pkl>"""
import sys,pickle,time,collections
sys.path.insert(0,sys.argv[1])
import numpy as np, pandas as pd
from zucai.predict.goal_pricing import t164_expected_lineup as E
t0=time.time(); D=collections.defaultdict; d=sys.argv[2]
rows=[r for r in pickle.load(open(d+'/xi.pkl','rb')) if r[0]<'2025-08-01']; mv=pickle.load(open(d+'/mv.pkl','rb')); mins=pickle.load(open(d+'/mins.pkl','rb'))
clubs={n for m in mv.values() for z in m for n in (z[2],z[3]) if n is not None}; nums={x[2] for r in rows for x in (r[5],r[6]) if x[2] is not None}
print('俱乐部编号',len(clubs),'首发页里的编号',len(nums),'不在转会表里的（多半是国家队）',len(nums-clubs),flush=True)
hist=D(list); pos={}; X=[]; Y=[]; info=[]; stat=collections.Counter(); club={}
for n,r in enumerate(rows):
    ko=pd.Timestamp(r[0]); now=ko.value/86400e9; got=mins.get(r[1],{}); upd=[]
    for side,(st,bench,tid) in (('home',r[5]),('away',r[6])):
        team=r[3] if side=='home' else r[4]; past=hist[team][-10:][::-1]; start={p for p,_ in st}; isclub=tid in clubs
        if len(start)==11 and len(past)>=3 and E.clear([g for g,_ in past]):
            c=E.candidates([g for g,_ in past],ko,r[2],None,pos)
            if c:
                seen={}
                for g,sq in reversed(past):
                    for p in sq: seen[p]=g.kickoff.value/86400e9
                A=set(); B=set(); C=set()
                for p in c:
                    s=seen.get(p,0); k=[z for z in mv.get(p,()) if z[1]<now and z[0]<now+1 and z[0]>=int(s)]
                    o=[z for z in k if z[2]==tid and z[3]!=tid]
                    if o and not any(z[3]==tid and z[0]>=o[-1][0] for z in k): A.add(p)
                    if isclub and k and k[-1][3] is not None and k[-1][3]!=tid and not any(z[3]==tid and z[0]>=k[-1][0] for z in k): B.add(p)
                    if isclub and p in club and club[p][1]!=tid and club[p][0]>s: C.add(p)
                stat.update(队次=1,甲=len(A),甲却首发=len(A&start),乙多认=len(B-A),乙多认却首发=len((B-A)&start),丙多认=len(C-A-B),丙多认却首发=len((C-A-B)&start),甲有丙没有=len(A-C),丙多认且乙没有=len(C-B))
                i=len(X); X.extend(v for _,v in c.values()); Y.extend(p in start for p in c); info.append((n,side,ko.value,E.model_group(r[2]),r[2],i,list(c),[l for l,_ in c.values()],(A,B,C),start,(ko-past[0][0].kickoff).days,tid))
        lines={p:q for p,q in st if q in ('G','D','M','F')}
        for p,q in st+bench:
            if q in ('G','D','M','F'): pos[p]=q
        mine={p for p,_ in st}|{p for p,_ in bench}
        if len(start)==11:
            hist[team].append((E.Game(ko,r[2],tuple(start),lines,{p:got[p] for p in mine if p in got} or {p:90 for p in start},set()),mine))
            if isclub: upd.extend((p,tid) for p in mine)
    for p,tid in upd: club[p]=(now,tid)
print('取完',len(info),len(X),dict(stat),round(time.time()-t0),flush=True)
pickle.dump((np.array(X,np.float32),np.array(Y,np.float32),info),open(sys.argv[3],'wb'),4); print(round(time.time()-t0))
