"""在场净胜球分：粗看有没有用。只用 2025-08-01 以前开球的场（选参窗口开始以前），不碰选参、留出两段。
用法：python -B pm.py <seg.pkl> <半衰期天> <力度,力度,…>"""
import sys,pickle,time,datetime as dt
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
d=pickle.load(open(sys.argv[1],'rb')); H=float(sys.argv[2]); LAM=[float(x) for x in sys.argv[3].split(',')]
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=np.array([day(m[1]) for m in meta]); STOP=day('2025-08-01T00:00:00+00:00')
rows=[r for r in d['rows'] if ko[r[0]]<STOP]; n=len(rows); P=len(d['pid'])
mi=np.array([r[0] for r in rows]); ln=np.array([r[1] for r in rows],float); gd=np.array([r[2] for r in rows],float)
I=[];J=[];V=[]
for k,r in enumerate(rows):
    I+= [k]*(len(r[3])+len(r[4])); J+=r[3]+r[4]; V+=[1.]*len(r[3])+[-1.]*len(r[4])
X=sp.csr_matrix((V,(I,J)),shape=(n,P)); men=np.array([len(r[3])-len(r[4]) for r in rows],float)
teams={}; tix=lambda t:teams.setdefault(t,len(teams))
hid=np.array([tix(m[3]) for m in meta]); aid=np.array([tix(m[4]) for m in meta]); fg=np.array([m[5]-m[6] for m in meta],float); T=len(teams)
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
print('段',n,'人',P,'队',T,'场',int((ko<STOP).sum()))
def solve(A,b,x0=None):
    x,info=cg(A,b,x0=x0,rtol=1e-6,maxiter=2000); assert info==0; return x
out={l:[] for l in LAM}; base=[]; t0=time.time(); prev={}
for a,b in zip(months,months[1:]):
    use=ko[mi]<a; w=(ln/90)*np.exp(-np.log(2)*(a-ko[mi])/H); w=np.where(use,w,0); keep=use
    y=gd*90/ln
    # 每场一行的球队底子：主场＋两队（岭）
    mk=ko<a; wm=np.exp(-np.log(2)*(a-ko[mk])/H); m=mk.sum()
    Z=sp.csr_matrix((np.r_[np.ones(m),np.ones(m),-np.ones(m)],(np.r_[np.arange(m)]*0 if False else np.r_[np.arange(m),np.arange(m),np.arange(m)],np.r_[np.zeros(m,int),1+hid[mk],1+aid[mk]])),shape=(m,1+T))
    reg=sp.diags(np.r_[1e-6,np.full(T,3.0)]); tb=solve(Z.T@sp.diags(wm)@Z+reg,Z.T@(wm*fg[mk]))
    test=np.where((ko>=a)&(ko<b))[0]; pred=tb[0]+tb[1+hid[test]]-tb[1+aid[test]]; base+=list(zip(test,fg[test]-pred))
    F=sp.hstack([sp.csr_matrix(np.ones((keep.sum(),1))),sp.csr_matrix(men[keep][:,None]),X[keep]]).tocsr(); W=sp.diags(w[keep]); G=F.T@W@F; rhs=F.T@(w[keep]*y[keep])
    for lam in LAM:
        be=solve(G+sp.diags(np.r_[1e-6,1e-3,np.full(P,lam)]),rhs,prev.get(lam)); prev[lam]=be; pb=be[2:]
        s=np.array([[pb[x].sum() for x in xi] for xi in d['xi']]) if True else None
        ref={}
        for k in np.where(mk)[0]:
            wk=np.exp(-np.log(2)*(a-ko[k])/H)
            for side,t in ((0,hid[k]),(1,aid[k])):
                q=ref.setdefault(t,[0,0,0]); q[0]+=wk*s[k,side]; q[1]+=wk; q[2]+=1
        for k in test:
            r=[]
            for side,t in ((0,hid[k]),(1,aid[k])):
                q=ref.get(t); r.append(s[k,side]-q[0]/q[1] if q and q[2]>=5 else np.nan)
            out[lam].append((r[0]-r[1],s[k,0]-s[k,1],be[0],be[1]))
res=dict(base); e=np.array([v for _,v in base])
print('测的场',len(e),'底子残差方差',round(e.var(),4),round(time.time()-t0),'秒')
for lam in LAM:
    A=np.array(out[lam]); dl=A[:,0]; ok=np.isfinite(dl); x=dl[ok]; z=e[ok]
    sl=(x@(z-z.mean()))/(x@x-len(x)*x.mean()**2) if len(x) else 0; se=np.sqrt(((z-z.mean()-sl*(x-x.mean()))**2).sum()/(len(x)-2)/((x-x.mean())**2).sum())
    x2=A[:,1]; s2=(x2@(e-e.mean()))/((x2-x2.mean())**2).sum(); se2=np.sqrt(((e-e.mean()-s2*(x2-x2.mean()))**2).sum()/(len(e)-2)/((x2-x2.mean())**2).sum())
    print(f'力度{lam:g}: 认得的 {ok.sum()} 场；和平时首发的差 sd {x.std():.3f}，斜率 {sl:.2f}±{se:.2f}（t={sl/se:.1f}），多解释 {100*(1-((z-z.mean()-sl*(x-x.mean()))**2).sum()/((z-z.mean())**2).sum()):.2f}%；合计差 sd {x2.std():.2f} 斜率 {s2:.2f} t={s2/se2:.1f}；主场 {A[-1,2]:.2f}，多一人 {A[-1,3]:.2f}')
