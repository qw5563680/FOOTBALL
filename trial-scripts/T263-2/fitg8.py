"""参考改法自己造出来的列（g6.npz）放进外面那一层，老比赛猜得准不准。2024-01 到 2025-07 逐月重学、只考下一个月；只读、断网，只看 2025-08 以前。
底子＝近况两份＋赛程三样两边＋程序自己的猜首发六列（不带转会）；「不猜走了的人」＝只把猜首发那六列换成带转会的；再加走、来。学法照 fitworth.py（T269 的学法），带方向的列只许往一边（和程序一样）。
旧账界限版：走来两样按 g7.npz 里不同的旧账界限各配一遍。
用法（多一个 g7.npz 放最后）：fitg6.py <table.npz> <walk 目录> <g6.npz> <出口.pkl> <src> [自己：训练用那个月自己拟合的底数，照现在的程序；默认用没见过赛果的底数]"""
import sys,time,pickle
from pathlib import Path
import numpy as np
sys.path.insert(0, sys.argv[5])
from zucai.predict.derive import crs, had, ttg
from zucai.predict.goal_pricing.model import score_matrix
from zucai.predict.goal_pricing.replay import _score_label
t0=time.time(); say=lambda *a: print(*a,flush=True); OWN=not(len(sys.argv)>7 and sys.argv[7]=="没见过"); G7=np.load(sys.argv[6])
T=np.load(sys.argv[1]); walk=Path(sys.argv[2]); G=np.load(sys.argv[3])
day=T["day"].astype("datetime64[D]").astype(int); n=len(day); side=np.repeat(np.arange(n),2)
truth=T["truth"].astype(float); league=T["league"].astype(bool); form,context=(T[k].astype(float) for k in ("form","context")); swap=np.arange(2*n)^1; C0=context[:,:5]
place={m:i for i,m in enumerate(G["match"].tolist())}; at=np.array([place.get(m,-1) for m in T["match"].tolist()]); found=at>=0
pair_of=lambda i: np.stack((2*i,2*i+1),1).ravel()
def take(name,width):
    out=np.zeros((2*n,width)); out[np.repeat(found,2)]=G[name][pair_of(at[found])]; return out
old,new,raw=take("old",6),take("new",14),take("raw",4)
say("表",n,"场；对上",int(found.sum()),"场；老六列和表里最大差",float(np.abs(old-T["personnel"])[np.repeat(found,2)].max()))
flags,sig,moves=new[:,4:8],new[:,8:10],new[:,10:14]
assert G7["match"].tolist()==G["match"].tolist()
def limited(name):
    v=np.full((2*n,2),np.nan); v[np.repeat(found,2)]=G7[name][pair_of(at[found])]; ok=np.isfinite(v[:,0]); v=np.where(ok[:,None],v,0.0); f=ok.astype(float)
    return np.column_stack((f,f[swap],f,f[swap])), np.column_stack((-v[:,0],v[swap][:,0],v[:,1],-v[swap][:,1]))
f0,m0=limited("v0"); say("不设界限和 g6 里的一样吗：",float(np.abs(f0-flags).max()),float(np.abs(m0-moves).max()))
base=[form,C0,context[:,5:],context[swap][:,5:]]
WAYS={"底子":(base+[old],2),"不设界限":(base+[new[:,:4],flags,sig,moves],6)}
for k,name in (("240","八个月内"),("210","七个月内"),("180","半年内"),("150","五个月内"),("120","四个月内")):
    f,m=limited("v"+k); WAYS[name]=(base+[new[:,:4],f,sig,m],6)
ws={}
for p in sorted(walk.glob("*.npz")):
    z=np.load(p); full={k:np.full((n,2),np.nan,np.float32) for k in ("strength","offset")}
    for k in full: full[k][z["take"]]=z[k]
    level=np.full(n,np.nan,np.float32); level[z["take"]]=z["level"]; ws[p.stem]=dict(**{k:v.ravel().astype(float) for k,v in full.items()},level=np.exp(level.astype(float)),shape=z["shape"],new=z["take"][z["new"]])
H={k:np.full(2*n,np.nan) for k in ("strength","offset")}
for m,w in ws.items():
    for k in H: H[k][pair_of(w["new"])]=w[k][pair_of(w["new"])]
honest=np.isfinite(H["offset"])
src=(Path(__file__).resolve().parents[2]/"groups/w2.py").read_text(encoding="utf-8"); a,b=src.index("def newton("),src.index("LF = {"); exec(src[a:b])
LF={(h,a):_score_label(h,a) for h in range(20) for a in range(20)}
def losses(off,idx,level,rho):
    out=np.empty((len(idx),3))
    for j,i in enumerate(idx):
        m=score_matrix(np.exp(off[2*i]),np.exp(off[2*i+1]),league_mean=level[i],dispersion=1.0,rho=rho); h,a=int(truth[2*i]),int(truth[2*i+1]); w=had(m)
        out[j]=-np.log(max(w["h" if h>a else "d" if h==a else "a"],1e-15)),-np.log(max(crs(m)[LF[h,a]],1e-15)),-np.log(max(ttg(m)["7+" if h+a>=7 else str(h+a)],1e-15))
    return out
res={k:[] for k in WAYS}; pois={k:[] for k in WAYS}; coef=[]; order=[]
def parts(v): return np.column_stack([(v-v[swap])/2,(v+v[swap])/2])
for month in [m for m in sorted(ws) if "2024-01"<=m<="2025-07"]:
    w=ws[month]; at0=np.datetime64(month+"-01").astype("datetime64[D]").astype(int); test=w["new"]; order.append(test); base_off,base_str=(w["offset"],w["strength"]) if OWN else (H["offset"],H["strength"])
    past=(day<at0)[side]&(np.isfinite(base_off) if OWN else honest); wt=(2.0**(-(at0-day)/730.0))[side]; rho=float(w["shape"][1]); intest=np.isin(side,test); row={}
    for name,(blocks,sg) in WAYS.items():
        x=np.column_stack(blocks); k=x.shape[1]; new_off=w["offset"].copy()
        for want in (True,False):
            tr,te=past&(league==want),intest&(league==want); xs=np.column_stack((x,parts(base_str)))[tr]; xt=np.column_stack((x,parts(w["strength"])))[te]
            fc=32; lo=np.r_[np.zeros(fc),np.full(k-fc-sg,-6.0),np.zeros(sg),np.full(2,-6.0)]
            b=newton(xs,truth[tr],wt[tr],base_off[tr],lo,np.full(k+2,6.0),np.r_[np.full(k,1.0),np.zeros(2)]); new_off[te]+=xt@b; row[name,want]=b[k-sg:k]
        res[name].append(losses(new_off,test,w["level"],rho)); e=new_off[intest]; pois[name].append((np.exp(e)-truth[intest]*e).reshape(-1,2).sum(1))
    coef.append((month,row)); say(month,len(test),{k:np.round(v,3).tolist() for k,v in row.items() if k[0] in ("不设界限","一年内")},round(time.time()-t0),"秒")
idx=np.concatenate(order); kn=(flags[:,0]==1).astype(float); own=np.column_stack([np.where(kn==1,-moves[:,0],0),np.where(flags[:,2]==1,moves[:,2],0)])
pickle.dump(dict(idx=idx,res={k:np.vstack(v) for k,v in res.items()},pois={k:np.concatenate(v) for k,v in pois.items()},coef=coef,own=own,kn=kn),open(sys.argv[4],"wb"),4); say("完",round(time.time()-t0),"秒")
