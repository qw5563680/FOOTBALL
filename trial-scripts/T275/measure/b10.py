"""照程序的办法学：训练行用当月那份模型自己的数（见过赛果），近的比赛多算（半衰期两年），联赛、非联赛各学各的；考下一个月。2024-01 到 2025-07。
a6.py <table.npz> <walk> <src> <groups/w2.py> <M.npz> <F.npz> <y2.npy> <leg2.npz> <出口.npz> <y3.npz>
比 a6 多两样：T261 名单装上以后的比分（查不到的、记错队的不用）；第二场只认「淘汰赛、头一场分出胜负」的。"""
import sys,time
from pathlib import Path
import numpy as np
from scipy.optimize import minimize_scalar
sys.path.insert(0,sys.argv[3])
from zucai.predict.goal_pricing.model import score_matrix
t0=time.time(); say=lambda *a: print(*a,flush=True)
T=np.load(sys.argv[1]); walk=Path(sys.argv[2]); day=T["day"].astype("datetime64[D]").astype(int); n=len(day); side=np.repeat(np.arange(n),2)
truth=T["truth"].astype(float); league=T["league"].astype(bool); form,context,person=(T[k].astype(float) for k in ("form","context","personnel")); swap=np.arange(2*n)^1; C0=context[:,:5]
Z=np.load(sys.argv[5]); F=np.load(sys.argv[6]); K=np.load(sys.argv[8]); Y3=np.load(sys.argv[10]); src=Path(sys.argv[4]).read_text(encoding="utf-8"); a,b=src.index("def newton("),src.index("LF = {"); exec(src[a:b])
x=np.column_stack([form,C0,context[:,5:],context[swap][:,5:],person]); k=x.shape[1]; fc=32
G=np.arange(10); LFAC=np.cumsum(np.log(np.maximum(G,1))); hh,aa=np.divmod(np.arange(100),10); eq=hh==aa; tot=hh+aa
def grids(lh,la,rho):   # 和 score_matrix 一样，拉开程度＝1，一次算很多场
    h,a=np.exp(lh),np.exp(la); r=np.clip(rho,-0.999/np.maximum(h,a),0.999/np.maximum(1.0,h*a)); J=(G[None,:]*lh[:,None]-LFAC)[:,:,None]+(G[None,:]*la[:,None]-LFAC)[:,None,:]
    J[:,0,0]+=np.log1p(-h*a*r); J[:,0,1]+=np.log1p(h*r); J[:,1,0]+=np.log1p(a*r); J[:,1,1]+=np.log1p(-r); P=np.exp(J-J.max((1,2),keepdims=True)).reshape(len(lh),100); return P/P.sum(1,keepdims=True)
chk=grids(np.array([.3,-.4]),np.array([-.2,.6]),-.015); ref=[score_matrix(np.exp(p),np.exp(q),league_mean=1.3,dispersion=1.0,rho=-.015).ravel() for p,q in ((.3,-.2),(-.4,.6))]; say('一次算很多场和程序的 score_matrix 最大差',np.abs(chk-ref).max())
res=lambda h,a:np.where(h>a,0,np.where(h==a,1,2)); R=np.stack([hh>aa,eq,hh<aa],1).astype(float); Gt=np.stack([np.minimum(tot,7)==t for t in range(8)],1).astype(float)
def loss(P,h,a): i=np.arange(len(h)); return np.stack([-np.log((P@R)[i,res(h,a)]),-np.log(P[i,np.minimum(h,9)*10+np.minimum(a,9)]),-np.log((P@Gt)[i,np.minimum(h+a,7)])],1)
def fit(P,c,S,w,ridge,extra=None):   # S：(100,k) 或者每场再乘一个数 extra：(N,k)
    v=np.zeros(S.shape[1]); E=np.ones((len(c),S.shape[1])) if extra is None else extra; obs=(w[:,None]*E*S[c]).sum(0)
    for _ in range(30):
        q=P*np.exp((E*v)@S.T); q/=q.sum(1,keepdims=True); m=(q@S)*E; g=obs-(w[:,None]*m).sum(0)-ridge*v
        H=np.zeros((len(v),len(v)))
        for i in range(len(v)):
            for j in range(len(v)): H[i,j]=(w*E[:,i]*E[:,j]*(q@(S[:,i]*S[:,j]))).sum()-(w*m[:,i]*m[:,j]).sum()
        s=np.linalg.solve(H+np.diag(np.full(len(v),ridge)),g); v+=s
        if np.abs(s).max()<1e-8: break
    return v
ws={}
for p in sorted(walk.glob("*.npz")):
    if p.stem<'2024-01' or p.stem>'2025-07': continue
    ws[p.stem]=p
honest0=np.zeros(2*n,bool)
for p in sorted(walk.glob("*.npz")):
    z=np.load(p); i=z['take'][z['new']]; honest0[2*i]=honest0[2*i+1]=True
D2=np.stack([eq&(hh<=1),eq&(hh>=2)],1).astype(float); D1=eq[:,None].astype(float); TH,TA,OK=Y3['h'].astype(int),Y3['a'].astype(int),Y3['ok']; two=K['tie']==2
TR=np.empty(2*n); TR[0::2],TR[1::2]=TH,TA
names=['原样','联赛：1:1 以下、2:2 以上各一个','联赛：平局一个常数','非联赛：平局一个常数','非联赛：第二回合另一个','非联赛：常数＋第二回合']; out={m:[] for m in names}; keep=[]; T1={}; HDA=np.stack([hh>aa_,hh==aa_,hh<aa_],1).astype(float) if (aa_:=np.tile(np.arange(10),10)) is not None else None; TWO=[]
for month,p in ws.items():
    z=np.load(p); off=np.full((n,2),np.nan); off[z["take"]]=z["offset"]; off=off.ravel(); wide,rho=map(float,z["shape"][:2]); test=z["take"][z["new"]]; test=test[OK[test]]; at0=np.datetime64(month+"-01").astype("datetime64[D]").astype(int); past=(day<at0)[side]; at=(2.0**(-(at0-day)/730.0))[side]; new=off.copy(); intest=np.isin(side,test)
    fitted=np.zeros(2*n,bool)
    for want in (True,False):
        tr,te=past&np.isfinite(off)&(league==want)&OK[side],intest&(league==want); b_=newton(x[tr],TR[tr],at[tr],off[tr],np.r_[np.zeros(fc),np.full(k-fc,-6.0)],np.full(k,6.0),np.full(k,1.0)); new[tr]+=x[tr]@b_; new[te]+=x[te]@b_; fitted|=tr
    th,ta=TH,TA; P=grids(new[2*test],new[2*test+1],rho); L=league[2*test]; base=loss(P,th[test],ta[test]); W0=P@HDA; W1=W0.copy(); got={m:np.zeros((len(test),3)) for m in names}; coef={}
    for want in (True,False):
        r=np.where(fitted[0::2]&(league[0::2]==want))[0]; Q=grids(new[2*r],new[2*r+1],rho); c=np.minimum(th[r],9)*10+np.minimum(ta[r],9); w=at[2*r]; m=L==want; y_=(th[r]==ta[r]); coef[want]=(100*np.average(y_,weights=w),100*np.average((Q@D1)[:,0],weights=w))
        def put(name,S,extra=None,te=None):
            v=fit(Q,c,S,w,20.0,extra); E=np.ones((int(m.sum()),S.shape[1])) if te is None else te; q=P[m]*np.exp((E*v)@S.T); q/=q.sum(1,keepdims=True); got[name][m]=loss(q,th[test][m],ta[test][m])-base[m]; coef[name]=np.round(v,3).tolist(); return q
        if want: q=put(names[1],D2); W1[m]=q@HDA; T1.setdefault('联赛新平',[]).append((q@D1)[:,0]); T1.setdefault('联赛原平',[]).append((P[m]@D1)[:,0]); put(names[2],D1)
        else:
            tw,tt=two[r].astype(float)[:,None],two[test][m].astype(float)[:,None]; put(names[3],D1); W1[m]=put(names[4],D1,tw,tt)@HDA; q=put(names[5],np.column_stack([D1,D1]),np.column_stack([np.ones(len(r)),tw]),np.column_stack([np.ones(int(m.sum())),tt])); T1.setdefault('非联赛新平',[]).append((q@D1)[:,0])
    for m in names: out[m].append(got[m])
    TWO.append(np.stack([W0,W1],1))
    keep.append(np.column_stack([test,np.full(len(test),at0)])); say(month,'训练里 真平/报平 联赛 %.2f/%.2f 非联赛 %.2f/%.2f'%(*coef[True],*coef[False]),{k_:v for k_,v in coef.items() if not isinstance(k_,bool)},round(time.time()-t0),'秒')
idx=np.concatenate([k_[:,0] for k_ in keep]); wk=day[idx]//7; L=league[2*idx]; tw=two[idx]
def ci(d,m):
    u,i=np.unique(wk[m],return_inverse=True); s=np.bincount(i,d[m]); c=np.bincount(i); r=np.random.default_rng(7).integers(0,len(u),(3000,len(u))); b=s[r].sum(1)/c[r].sum(1); return f'{100*d[m].mean():+.3f}（{100*np.quantile(b,.025):+.3f}, {100*np.quantile(b,.975):+.3f}）'
for name in names[1:]:
    d=np.vstack(out[name]); g=((('联赛',L),) if name.startswith('联赛') else (('非联赛',~L),('其中第二回合',~L&tw),('其中别的',~L&~tw)))
    for s,m in g: say(f'{name}｜{s} {int(m.sum())} 场｜胜平负 {ci(d[:,0],m)}｜比分 {ci(d[:,1],m)}｜总进球 {ci(d[:,2],m)}')
np.savez_compressed(sys.argv[9],idx=idx,**{f'd{i}':np.vstack(out[m]) for i,m in enumerate(names)},**{k_:np.concatenate(v) for k_,v in T1.items()},hda=np.concatenate(TWO))
