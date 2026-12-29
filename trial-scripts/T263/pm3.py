"""在场净胜球分的几种写法各剩多少信息。只用 2025-08-01 以前开球的场；首发用真首发。
用法：python -B pm2.py <seg.pkl> <半衰期,…> <力度,…>"""
import sys,pickle,time,datetime as dt,collections
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
d=pickle.load(open(sys.argv[1],'rb')); t0=time.time()
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=np.array([day(m[1]) for m in meta]); N=int((ko<day('2025-08-01T00:00:00+00:00')).sum()); P=len(d['pid'])
rows=[r for r in d['rows'] if r[0]<N]; mi=np.array([r[0] for r in rows]); ln=np.array([r[1] for r in rows],float); y=np.array([r[2] for r in rows],float)*90/ln
I=[];J=[];V=[]
for k,r in enumerate(rows): I+=[k]*(len(r[3])+len(r[4])); J+=r[3]+r[4]; V+=[1.]*len(r[3])+[-1.]*len(r[4])
X=sp.hstack([sp.csr_matrix(np.ones((len(rows),1))),sp.csr_matrix(np.array([len(r[3])-len(r[4]) for r in rows],float)[:,None]),sp.csr_matrix((V,(I,J)),shape=(len(rows),P))]).tocsr()
A1=sp.csr_matrix((np.ones(11*N),(np.repeat(np.arange(N),11),np.concatenate([d['xi'][k][0] for k in range(N)]))),shape=(N,P)); A2=sp.csr_matrix((np.ones(11*N),(np.repeat(np.arange(N),11),np.concatenate([d['xi'][k][1] for k in range(N)]))),shape=(N,P))
teams={}; tix=lambda t:teams.setdefault(t,len(teams)); hid=np.array([tix(m[3]) for m in meta[:N]]); aid=np.array([tix(m[4]) for m in meta[:N]]); fg=np.array([m[5]-m[6] for m in meta[:N]],float); tg=np.array([m[5]+m[6] for m in meta[:N]],float); T=len(teams)
lgs={}; lg=np.array([lgs.setdefault(m[2],len(lgs)) for m in meta[:N]]); Q=len(lgs)
seq=collections.defaultdict(list)
for k in range(N): seq[hid[k]].append((k,0)); seq[aid[k]].append((k,1))
pos=np.zeros((N,2),int)
for t,l in seq.items():
    for i,(k,s) in enumerate(l): pos[k,s]=i
def solve(A,b,x0=None):
    x,i=cg(A,b,x0=x0,rtol=1e-6,maxiter=2000); assert i==0; return x
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
def t_of(x,z):
    ok=np.isfinite(x).all(axis=1) if x.ndim>1 else np.isfinite(x); x=x[ok] if x.ndim>1 else x[ok][:,None]; z=z[ok]; C=np.c_[np.ones(len(z)),x]; b,*_=np.linalg.lstsq(C,z,rcond=None); r=z-C@b; cov=np.linalg.inv(C.T@C)*(r@r)/(len(z)-C.shape[1]); return len(z),' '.join(f'{b[i]:.2f}(t{b[i]/np.sqrt(cov[i,i]):.1f})' for i in range(1,len(b))),round(100*(1-r@r/((z-z.mean())@(z-z.mean()))),2)
for H in map(float,sys.argv[2].split(',')):
    base=[]
    for lam in map(float,sys.argv[3].split(',')):
        out=[]; prev=None
        for a,b in zip(months,months[1:]):
            c=np.searchsorted(ko,a); use=mi<c; w=(ln[use]/90)*np.exp(-np.log(2)*(a-ko[mi[use]])/H); F=X[use]
            be=solve(F.T@sp.diags(w)@F+sp.diags(np.r_[1e-6,1e-3,np.full(P,lam)]),F.T@(w*y[use]),prev); prev=be; s=np.c_[A1@be[2:],A2@be[2:]]
            m=c; wm=np.exp(-np.log(2)*(a-ko[:m])/365); one=np.ones(m); ar=np.arange(m)
            Z=sp.csr_matrix((np.r_[one,one,-one],(np.r_[ar,ar,ar],np.r_[lg[:m],Q+hid[:m],Q+aid[:m]])),shape=(m,Q+T)); tb=solve(Z.T@sp.diags(wm)@Z+sp.diags(np.r_[np.full(Q,.5),np.full(T,3.)]),Z.T@(wm*fg[:m]))
            wr=np.exp(-np.log(2)*(a-ko[:m])/730)
            for k in range(c,np.searchsorted(ko,b)):
                v=[]; fm=[]
                for sd,t in ((0,hid[k]),(1,aid[k])):
                    h=seq[t][:pos[k,sd]]
                    if len(h)<8: v.append((np.nan,)*3); continue
                    q=np.array([s[i,j] for i,j in h]); wk=np.array([wr[i] if i<m else 1. for i,_ in h]); v.append((s[k,sd]-(q@wk)/wk.sum(),s[k,sd]-q[-10:].mean(),q[-10:].mean()-(q@wk)/wk.sum()))
                for sd,t in ((0,hid[k]),(1,aid[k])):
                    h=seq[t][:pos[k,sd]][-10:]
                    fm.append(np.mean([(1 if j==0 else -1)*(fg[i]-(tb[lg[i]]+tb[Q+hid[i]]-tb[Q+aid[i]])) for i,j in h]) if len(h)>=8 else np.nan)
                e=fg[k]-(tb[lg[k]]+tb[Q+hid[k]]-tb[Q+aid[k]]); out.append((*[v[0][i]-v[1][i] for i in range(3)],e,fm[0]-fm[1]))
        O=np.array(out); z=O[:,3]
        C=np.c_[O[:,4],O[:,2],O[:,1]]; ok=np.isfinite(C).all(axis=1)
        print(f'半衰期{H:g} 力度{lam:g}｜只有近况 {t_of(O[:,4],z)}｜近况＋近十场和两年比＋今天和近十场比 {t_of(C,z)}｜近况和换人两列的相关 {np.corrcoef(C[ok].T)[0,1]:.2f} {np.corrcoef(C[ok].T)[0,2]:.2f}')
print(round(time.time()-t0),'秒')
