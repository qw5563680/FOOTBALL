"""猜首发时按这支队常用的阵型配人（后卫、中场、前锋各几个），比只挑把握最大的十个，猜中多不多。只用 2025-08-01 以前开球的场。
用法：python -B quota.py <zucai.db>"""
import sys,sqlite3,time,collections,datetime as dt
import numpy as np
from scipy.special import expit
t0=time.time(); C=collections.Counter; D=collections.defaultdict
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
rows={}
for fx,side,ver,role,pid,pos,tid,ko in db.execute("select l.provider_fixture_id,l.side,l.version,l.role,l.player_id,l.position,l.provider_team_id,m.kickoff_utc from match_lineups l join matches m on m.match_id=l.match_id where l.role in ('start','bench') and l.player_id is not null and l.provider='apif' and m.kickoff_utc<'2025-08-01'"):
    k=(fx,side,pid)
    if k not in rows or rows[k][0]<ver: rows[k]=(ver,role,(pos or '')[:1].upper() or None,tid,ko)
G={}
for (fx,side,pid),(v,role,pos,tid,ko) in rows.items():
    g=G.setdefault((fx,side),dict(x={},b=set(),t=tid,k=day(ko)))
    if role=='start': g['x'][pid]=pos
    else: g['b'].add(pid)
seq=D(list)
for g in G.values():
    if len(g['x'])==11: seq[g['t']].append(g)
S=[]
for t,l in seq.items():
    l.sort(key=lambda g:g['k'])
    for i in range(3,len(l)):
        h=l[max(0,i-10):i][::-1]; now=l[i]
        if now['k']-h[0]['k']>120 or sum(len([1 for p in g['x'].values() if p])==11 for g in h)<3: continue
        w=0.7**np.arange(len(h)); pool={}
        for j,g in enumerate(h):
            for p in g['x']: pool.setdefault(p,[0]*10)[j]=2
            for p in g['b']: pool.setdefault(p,[0]*10)[j]=1
        ids=[];X=[];ln=[]
        for p,v in pool.items():
            v=np.array(v[:len(h)]); st=v==2
            if not st.any(): continue
            line=C(g['x'][p] for g in h if g['x'].get(p)); 
            if not line: continue
            ids.append(p); ln.append(line.most_common(1)[0][0]); rest=now['k']-h[0]['k']
            X.append([v[0]==2,(w*st).sum()/w.sum(),st[:3].mean(),(v[0]==2)*(rest<4),rest<4,v[0]==1,v[0]==0,(v[:2]==0).all(),(v[:3]==0).all(),(w*st).sum()/max((w*(v>0)).sum(),1e-9)])
        q=C(tuple(C(g['x'].values()).get(z,0) for z in 'DMF') for g in h[:5] if all(g['x'].values()))
        S.append((now['k'],ids,np.array(X,float),ln,set(now['x']),q.most_common(1)[0][0] if q else None,tuple(C(h[0]['x'].values()).get(z,0) for z in 'DMF'),C(now['x'].values()) if all(now['x'].values()) else None))
S.sort(key=lambda s:s[0]); cut=day('2024-08-01T00:00:00+00:00'); tr=[s for s in S if s[0]<cut]; te=[s for s in S if s[0]>=cut]
X=np.concatenate([s[2] for s in tr]); y=np.concatenate([[p in s[4] for p in s[1]] for s in tr]).astype(float)
Z=np.c_[np.ones(len(y)),X]; b=np.zeros(Z.shape[1]); R=np.eye(len(b)); R[0,0]=0
for _ in range(50):
    p=expit(Z@b); st=np.linalg.solve((Z*(p*(1-p))[:,None]).T@Z+R,Z.T@(p-y)+R@b); b-=st
    if abs(st).max()<1e-7: break
hit=D(list); same=[]
for k,ids,x,ln,act,q,last,now in te:
    pr=expit(b[0]+x@b[1:]); o=sorted(range(len(ids)),key=lambda i:(-pr[i],ids[i])); gk=[i for i in o if ln[i]=='G'][:1]; out=[i for i in o if ln[i]!='G']
    if not gk or len(out)<10 or q is None: continue
    hit['挑把握最大的十个'].append(len({ids[i] for i in gk+out[:10]}&act))
    for name,quota in (('按近五场最常用的阵型配',q),('按上一场的阵型配',last)):
        if sum(quota)!=10: quota=q
        sel=[]
        for z,n in zip('DMF',quota): sel+= [i for i in out if ln[i]==z][:n]
        sel+=[i for i in out if i not in sel][:10-len(sel)]; hit[name].append(len({ids[i] for i in gk+sel}&act))
    if now: same.append((q==tuple(now.get(z,0) for z in 'DMF'),last==tuple(now.get(z,0) for z in 'DMF')))
for n,v in hit.items(): print(n,round(np.mean(v),3),'／11，队次',len(v))
print('常用阵型和这一场一样',np.mean([a for a,_ in same]).round(3),'上一场的和这一场一样',np.mean([a for _,a in same]).round(3),round(time.time()-t0),'秒')
