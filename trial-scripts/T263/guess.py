"""猜首发：加不加「上一场在不在比赛名单里」，猜中几个；猜出来的首发配在场净胜球分，还剩多少信息。
只用 2025-08-01 以前开球的场。没有用缺阵名单（程序里有名单的会更准一点）。用法：python -B guess.py <seg.pkl> <半衰期> <力度>"""
import sys,pickle,time,datetime as dt,collections
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
from scipy.special import expit
d=pickle.load(open(sys.argv[1],'rb')); H=float(sys.argv[2]); lam=float(sys.argv[3]); t0=time.time()
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=np.array([day(m[1]) for m in meta]); STOP=day('2025-08-01T00:00:00+00:00'); N=int((ko<STOP).sum())
order=np.argsort(ko,kind='stable'); assert (order==np.arange(len(ko))).all()
hist=collections.defaultdict(list); X=[];Y=[];K=[];S=[];Pn=[]
for k in range(N):
    for side,t in ((0,meta[k][3]),(1,meta[k][4])):
        g=hist[t][-10:][::-1]
        if len(g)>=3 and ko[k]-ko[g[0][0]]<120:
            pool={}
            for i,(j,s) in enumerate(g):
                for p in d['xi'][j][s]: pool.setdefault(p,[0]*10)[i]=2
                for p in d['bench'][j][s]: pool.setdefault(p,[0]*10)[i]=1
            w=0.7**np.arange(len(g)); act=set(d['xi'][k][side]); rest=ko[k]-ko[g[0][0]]
            for p,v in pool.items():
                v=np.array(v[:len(g)]); st=v==2
                if not st.any(): continue
                X.append([v[0]==2,(w*st).sum()/w.sum(),st[:3].mean(),(v[0]==2)*(rest<4),rest<4, v[0]==1, v[0]==0, (v[:2]==0).all(), (v[:3]==0).all(), (w*st).sum()/max((w*(v>0)).sum(),1e-9)])
                Y.append(p in act); K.append(k); S.append(side); Pn.append(p)
        hist[t].append((k,side))
X=np.array(X,float);Y=np.array(Y,float);K=np.array(K);S=np.array(S);Pn=np.array(Pn); print('候选',len(Y),round(time.time()-t0))
def fit(x,y):
    D=np.c_[np.ones(len(y)),x]; b=np.zeros(D.shape[1]); R=np.eye(len(b)); R[0,0]=0
    for _ in range(50):
        p=expit(D@b); g=D.T@(p-y)+R@b; h=(D*(p*(1-p))[:,None]).T@D+R; s=np.linalg.solve(h,g); b-=s
        if abs(s).max()<1e-7: break
    return b
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
arms={'不看替补名单':[0,1,2,3,4],'看':[0,1,2,3,4,5,6,7,8,9]}
rows=[r for r in d['rows'] if r[0]<N]; mi=np.array([r[0] for r in rows]); ln=np.array([r[1] for r in rows],float); gd=np.array([r[2] for r in rows],float); P=len(d['pid'])
I=[];J=[];V=[]
for k,r in enumerate(rows):
    I+=[k]*(len(r[3])+len(r[4])); J+=r[3]+r[4]; V+=[1.]*len(r[3])+[-1.]*len(r[4])
XX=sp.csr_matrix((V,(I,J)),shape=(len(rows),P)); men=np.array([len(r[3])-len(r[4]) for r in rows],float)
teams={}; tix=lambda t:teams.setdefault(t,len(teams)); hid=np.array([tix(m[3]) for m in meta]); aid=np.array([tix(m[4]) for m in meta]); fg=np.array([m[5]-m[6] for m in meta],float); T=len(teams)
def solve(A,b,x0=None):
    x,info=cg(A,b,x0=x0,rtol=1e-6,maxiter=2000); assert info==0; return x
hits={a:[] for a in arms}; got={a:[] for a in (*arms,'真首发')}; prev=None
for a,b in zip(months,months[1:]):
    use=mi<np.searchsorted(ko,a); wt=np.where(use,(ln/90)*np.exp(-np.log(2)*(a-ko[mi])/H),0); y=gd*90/ln
    F=sp.hstack([sp.csr_matrix(np.ones((use.sum(),1))),sp.csr_matrix(men[use][:,None]),XX[use]]).tocsr()
    be=solve(F.T@sp.diags(wt[use])@F+sp.diags(np.r_[1e-6,1e-3,np.full(P,lam)]),F.T@(wt[use]*y[use]),prev); prev=be; pb=be[2:]
    mk=np.where(ko<a)[0]; wm=np.exp(-np.log(2)*(a-ko[mk])/H); m=len(mk)
    Z=sp.csr_matrix((np.r_[np.ones(m),np.ones(m),-np.ones(m)],(np.r_[np.arange(m),np.arange(m),np.arange(m)],np.r_[np.zeros(m,int),1+hid[mk],1+aid[mk]])),shape=(m,1+T))
    tb=solve(Z.T@sp.diags(wm)@Z+sp.diags(np.r_[1e-6,np.full(T,3.0)]),Z.T@(wm*fg[mk]))
    s=lambda x:pb[x].sum(); ref={}
    for q,k in enumerate(mk):
        for side,t in ((0,hid[k]),(1,aid[k])):
            r=ref.setdefault(t,[0,0,0]); r[0]+=wm[q]*s(d['xi'][k][side]); r[1]+=wm[q]; r[2]+=1
    tr=K<np.searchsorted(ko,a); te=(ko[K]>=a)&(ko[K]<b); guess={}
    for name,c in arms.items():
        bb=fit(X[tr][:,c],Y[tr]); pr=expit(bb[0]+X[te][:,c]@bb[1:]); kk,ss,pp=K[te],S[te],Pn[te]
        o=np.lexsort((pp,-pr,ss,kk)); last=None
        for z in o:
            q=(kk[z],ss[z]); g=guess.setdefault((name,)+q,[])
            if len(g)<11: g.append(pp[z])
        for (nm,k,side),g in guess.items():
            if nm==name and len(g)==11: hits[name].append(len(set(g)&set(d['xi'][k][side])))
    for k in np.where((ko>=a)&(ko<b))[0]:
        e=fg[k]-(tb[0]+tb[1+hid[k]]-tb[1+aid[k]]); r=[ref.get(t) for t in (hid[k],aid[k])]
        if any(q is None or q[2]<5 for q in r): continue
        base=[q[0]/q[1] for q in r]
        for name in got:
            sq=[d['xi'][k][z] if name=='真首发' else guess.get((name,k,z)) for z in (0,1)]
            if any(g is None or len(g)!=11 for g in sq): got[name].append((np.nan,e)); continue
            got[name].append((s(sq[0])-base[0]-s(sq[1])+base[1],e))
for a in arms: print(a,'猜中',round(np.mean(hits[a]),3),'个／11，队次',len(hits[a]))
allok=np.isfinite(np.array([[v[0] for v in got[n]] for n in got])).all(axis=0)
for n in got:
    A=np.array(got[n])[allok]; x,z=A[:,0],A[:,1]; xc=x-x.mean(); sl=xc@z/(xc@xc); rr=z-z.mean()-sl*xc; se=np.sqrt(rr@rr/(len(x)-2)/(xc@xc)); print(n,'同一批',len(x),'场 斜率',round(sl,2),'t',round(sl/se,1),'多解释',round(100*(1-rr@rr/((z-z.mean())@(z-z.mean()))),2),'%')
print(round(time.time()-t0),'秒')
