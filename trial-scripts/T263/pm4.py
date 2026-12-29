"""一个分（净胜）还是两个分（进攻、防守分开）：对每队以后进几个球各多说中多少。只用 2025-08-01 以前开球的场，真首发。
用法：python -B pm4.py <zucai.db> <seg.pkl> <半衰期,…> <力度,…>"""
import sys,pickle,time,datetime as dt,collections,sqlite3
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
d=pickle.load(open(sys.argv[2],'rb')); t0=time.time()
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=np.array([day(m[1]) for m in meta]); N=int((ko<day('2025-08-01T00:00:00+00:00')).sum()); P=len(d['pid'])
# 段里只存了净胜球：一段里两边都进球的少，按净胜球的正负分给两边（两边各进一个的记成零比零，约占段的百分之一）
rows=[r for r in d['rows'] if r[0]<N]; mi=np.array([r[0] for r in rows]); ln=np.array([r[1] for r in rows],float); g=np.array([r[2] for r in rows],float); gh=np.maximum(g,0)*90/ln; ga=np.maximum(-g,0)*90/ln; R=len(rows)
Ih=[];Jh=[];Ia=[];Ja=[]
for k,r in enumerate(rows): Ih+=[k]*len(r[3]); Jh+=r[3]; Ia+=[k]*len(r[4]); Ja+=r[4]
XH=sp.csr_matrix((np.ones(len(Ih)),(Ih,Jh)),shape=(R,P)); XA=sp.csr_matrix((np.ones(len(Ia)),(Ia,Ja)),shape=(R,P))
men=np.array([len(r[3])-len(r[4]) for r in rows],float)[:,None]; one=np.ones((R,1)); z0=np.zeros((R,1))
X1=sp.hstack([sp.csr_matrix(one),sp.csr_matrix(men),XH-XA]).tocsr()
X2=sp.vstack([sp.hstack([sp.csr_matrix(np.c_[one,one,men]),XH,-XA]),sp.hstack([sp.csr_matrix(np.c_[one,z0,-men]),XA,-XH])]).tocsr()
A=[sp.csr_matrix((np.ones(11*N),(np.repeat(np.arange(N),11),np.concatenate([d['xi'][k][s] for k in range(N)]))),shape=(N,P)) for s in (0,1)]
teams={}; tix=lambda t:teams.setdefault(t,len(teams)); hid=np.array([tix(m[3]) for m in meta[:N]]); aid=np.array([tix(m[4]) for m in meta[:N]]); T=len(teams); gl=np.array([[m[5],m[6]] for m in meta[:N]],float)
lgs={}; lg=np.array([lgs.setdefault(m[2],len(lgs)) for m in meta[:N]]); Q=len(lgs)
seq=collections.defaultdict(list); pos=np.zeros((N,2),int)
for k in range(N):
    for s,t in ((0,hid[k]),(1,aid[k])): pos[k,s]=len(seq[t]); seq[t].append((k,s))
def solve(M,b):
    x,i=cg(M,b,rtol=1e-6,maxiter=3000); assert i==0; return x
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
def ols(x,z):
    ok=np.isfinite(x).all(axis=1); x=x[ok]; z=z[ok]; C=np.c_[np.ones(len(z)),x]; b,*_=np.linalg.lstsq(C,z,rcond=None); r=z-C@b; cov=np.linalg.inv(C.T@C)*(r@r)/(len(z)-C.shape[1]); return len(z),' '.join(f'{b[i]:.2f}(t{b[i]/np.sqrt(cov[i,i]):.1f})' for i in range(1,len(b))),round(100*(1-r@r/((z-z.mean())@(z-z.mean()))),2)
# 每队进球的底子：攻、防两组（岭），每场两行
o=np.ones(N); ar=np.arange(N)
Z=sp.vstack([sp.csr_matrix((np.r_[o,o,o,-o],(np.r_[ar,ar,ar,ar],np.r_[lg,np.full(N,Q),Q+1+hid,Q+1+T+aid])),shape=(N,Q+1+2*T)),sp.csr_matrix((np.r_[o,o,-o],(np.r_[ar,ar,ar],np.r_[lg,Q+1+aid,Q+1+T+hid])),shape=(N,Q+1+2*T))]).tocsr(); zy=np.r_[gl[:,0],gl[:,1]]; zk=np.r_[ko[:N],ko[:N]]
E=np.full((N,2),np.nan)
for a,b in zip(months,months[1:]):
    tr=zk<a; w=np.exp(-np.log(2)*(a-zk[tr])/365); F=Z[tr]; be=solve(F.T@sp.diags(w)@F+sp.diags(np.r_[np.full(Q,.1),1e-6,np.full(2*T,4.)]),F.T@(w*zy[tr])); te=(ko[:N]>=a)&(ko[:N]<b); p=Z@be; E[te,0]=gl[te,0]-p[:N][te]; E[te,1]=gl[te,1]-p[N:][te]
def feats(s1,s2,a,b):
    """两样：近十场减两年平时、今天减近十场；s1 自己这边用的分，s2 对手那边用的分"""
    c=np.searchsorted(ko[:N],a); wr=np.exp(-np.log(2)*(a-ko[:N])/730); out={}
    for k in range(c,np.searchsorted(ko[:N],b)):
        v=[]
        for sd,t in ((0,hid[k]),(1,aid[k])):
            h=seq[t][:pos[k,sd]]
            if len(h)<8: v.append(None); continue
            r=[]
            for s in (s1,s2):
                q=np.array([s[i,j] for i,j in h]); wk=np.array([wr[i] if i<c else 1. for i,_ in h]); rc=q[-10:].mean(); r+= [rc-(q@wk)/wk.sum(), s[k,sd]-rc]
            v.append(r)
        out[k]=v
    return out
for H in map(float,sys.argv[3].split(',')):
    for lam in map(float,sys.argv[4].split(',')):
        o1=[];o2=[];zz=[]
        for a,b in zip(months,months[1:]):
            c=np.searchsorted(ko,a); u=mi<c; w=(ln[u]/90)*np.exp(-np.log(2)*(a-ko[mi[u]])/H)
            F=X1[u]; b1=solve(F.T@sp.diags(w)@F+sp.diags(np.r_[1e-6,1e-3,np.full(P,lam)]),F.T@(w*(gh-ga)[u]))[2:]
            uu=np.r_[u,u]; F=X2[uu]; ww=np.r_[w,w]; b2=solve(F.T@sp.diags(ww)@F+sp.diags(np.r_[1e-6,1e-6,1e-3,np.full(2*P,lam)]),F.T@(ww*np.r_[gh,ga][uu]))[3:]
            s1=np.c_[A[0]@b1,A[1]@b1]; so=np.c_[A[0]@b2[:P],A[1]@b2[:P]]; sd_=np.c_[A[0]@b2[P:],A[1]@b2[P:]]
            f1=feats(s1,s1,a,b); f2=feats(so,sd_,a,b)
            for k in f1:
                for me,op in ((0,1),(1,0)):
                    if f1[k][me] is None or f1[k][op] is None: continue
                    o1.append([f1[k][me][0],f1[k][me][1],-f1[k][op][0],-f1[k][op][1]]); o2.append([f2[k][me][0],f2[k][me][1],-f2[k][op][2],-f2[k][op][3]]); zz.append(E[k,me])
        zz=np.array(zz); print(f'半衰期{H:g} 力度{lam:g}｜一个分 {ols(np.array(o1),zz)}｜攻防分开 {ols(np.array(o2),zz)}')
print(round(time.time()-t0),'秒')
