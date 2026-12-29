"""猜首发还能准多少：上一场同赛事被罚下的；已经换了队的（按后来在别队名单里露面估）。只用 2025-08-01 以前开球的场，没用缺阵名单。
用法：python -B guess2.py <zucai.db> <seg.pkl>"""
import sys,pickle,time,datetime as dt,collections,sqlite3
import numpy as np
from scipy.special import expit
d=pickle.load(open(sys.argv[2],'rb')); t0=time.time()
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=np.array([day(m[1]) for m in meta]); STOP=day('2025-08-01T00:00:00+00:00'); N=int((ko<STOP).sum())
pid=d['pid']; pid={p:i for i,p in enumerate(pid)} if not isinstance(pid,dict) else pid
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
red=collections.defaultdict(set)
for m,p in db.execute("select match_id,player_id from match_events where provider='apif' and event_type='Card' and player_id is not null and (lower(detail) like '%red%' or lower(detail) like '%second yellow%')"):
    if p in pid: red[m].add(pid[p])
# 每个人在哪天在哪支队的名单里（国家队也算在内，下面按「俱乐部赛事」分不开，所以只看同一类对手队：用队编号）
seen=collections.defaultdict(list)
for k in range(len(meta)):
    for side,t in ((0,meta[k][3]),(1,meta[k][4])):
        for p in list(d['xi'][k][side])+list(d['bench'][k][side]): seen[p].append((ko[k],t))
nat=set()
hist=collections.defaultdict(list); X=[];Y=[];K=[];S=[];Pn=[];gone=[];left=[];rs=[]
for k in range(N):
    for side,t in ((0,meta[k][3]),(1,meta[k][4])):
        g=hist[t][-10:][::-1]
        if len(g)>=3 and ko[k]-ko[g[0][0]]<120:
            prev=next((j for j,s in reversed(hist[t]) if meta[j][2]==meta[k][2]),None); off=red[meta[prev][0]] if prev is not None and ko[k]-ko[prev]<120 else ()
            pool={}
            for i,(j,s) in enumerate(g):
                for p in d['xi'][j][s]: pool.setdefault(p,[0]*10)[i]=2
                for p in d['bench'][j][s]: pool.setdefault(p,[0]*10)[i]=1
            w=0.7**np.arange(len(g)); act=set(d['xi'][k][side]); rest=ko[k]-ko[g[0][0]]
            for p,v in pool.items():
                v=np.array(v[:len(g)]); st=v==2
                if not st.any(): continue
                X.append([v[0]==2,(w*st).sum()/w.sum(),st[:3].mean(),(v[0]==2)*(rest<4),rest<4, v[0]==1, v[0]==0, (v[:2]==0).all(), (v[:3]==0).all(), (w*st).sum()/max((w*(v>0)).sum(),1e-9),p in off])
                Y.append(p in act); K.append(k); S.append(side); Pn.append(p); rs.append(rest)
                z=seen[p]; before=[q for q in z if ko[k]-60<=q[0]<ko[k]]; gone.append(bool(before) and before[-1][1]!=t and meta[k][2] not in ('国际友谊赛','世预赛','欧国联','欧锦赛','世界杯','美洲杯','非洲杯','亚洲杯'))
                after=[q for q in z if ko[k]<=q[0]<ko[k]+60]; left.append(bool(after) and all(q[1]!=t for q in after) and len(after)>=2)
        hist[t].append((k,side))
X=np.array(X,float);Y=np.array(Y,float);K=np.array(K);S=np.array(S);Pn=np.array(Pn);gone=np.array(gone);left=np.array(left);rs=np.array(rs)
f=X[:,-1]==1; print('上一场同赛事被罚下：',int(f.sum()),'人次，这一场首发',round(Y[f].mean(),3),'；没被罚下、上一场首发的',round(Y[(~f)&(X[:,0]==1)].mean(),3))
def fit(x,y):
    D=np.c_[np.ones(len(y)),x]; b=np.zeros(D.shape[1]); R=np.eye(len(b)); R[0,0]=0
    for _ in range(50):
        p=expit(D@b); g=D.T@(p-y)+R@b; h=(D*(p*(1-p))[:,None]).T@D+R; s=np.linalg.solve(h,g); b-=s
        if abs(s).max()<1e-7: break
    return b
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
arms={'只看替补名单':(list(range(10)),None),'再加罚下':(list(range(11)),None),'再去掉已经在别队露过面的':(list(range(11)),gone),'再去掉以后只在别队露面的（事后才知道，封顶）':(list(range(11)),left)}
hits={a:{} for a in arms}; redside=set(zip(K[f].tolist(),S[f].tolist())); longside=set(zip(K[rs>25].tolist(),S[rs>25].tolist()))
for a,b in zip(months,months[1:]):
    tr=K<np.searchsorted(ko,a); te=(ko[K]>=a)&(ko[K]<b)
    for name,(c,out) in arms.items():
        bb=fit(X[tr][:,c],Y[tr]); pr=expit(bb[0]+X[te][:,c]@bb[1:]); kk,ss,pp=K[te],S[te],Pn[te]
        if out is not None: pr=np.where(out[te],-1,pr)
        o=np.lexsort((pp,-pr,ss,kk)); G={}
        for z in o:
            g=G.setdefault((kk[z],ss[z]),[])
            if len(g)<11: g.append(pp[z])
        for q,g in G.items():
            if len(g)==11: hits[name][q]=len(set(g)&set(d['xi'][q[0]][q[1]]))
for n,h in hits.items(): print(n,'全部',round(np.mean(list(h.values())),3),len(h),'｜上一场有人被罚下的',round(np.mean([v for q,v in h.items() if q in redside]),3),sum(q in redside for q in h),'｜隔了 25 天以上的头一场',round(np.mean([v for q,v in h.items() if q in longside]),3),sum(q in longside for q in h))
print(round(time.time()-t0),'秒')
