"""逐样量：在「新模型照 T269」报的平局机会上再学一层，联赛、非联赛各学各的；每月只用以前月份没见过赛果的预测来学，考下一个月（2024-01 到 2025-07）。
负数＝更准。这一问（平不平）变多少，胜平负那一项就变多少（主、客两边按原来的比例分）。a2.py <M.npz> <F.npz> <y2.npy>"""
import sys
import numpy as np
Z=np.load(sys.argv[1]); F=np.load(sys.argv[2]); y=np.load(sys.argv[3]); L=Z['L']; pd=Z['pd'].astype(float); eh,ea=Z['eh'].astype(float),Z['ea'].astype(float); mon=Z['mon']; day=Z['day']; comp=Z['comp']; N=len(y)
lo=lambda p:np.log(p/(1-p)); base=lo(pd); t=np.log(eh+ea); gap=np.abs(np.log(eh/ea)); gd=np.abs(eh-ea); xh,xa=F['xh'],F['xa']; ph,pa=F['ph'],F['pa']; leg=F['leg']; seen=np.log1p(F['seen']); td=F['team_draw']; cd=F['comp_draw']
two=leg[:,0:1]; both=lambda a,b:np.column_stack([a+b,np.abs(a-b)])
sets={'①只分开学一个常数':[], '②常数＋斜率':[base], '③＋接近、总进球':[base,t,gap,t*t,gap*gap,t*gap], '④＋两回合的第二场':[two], '④b 第二场分平着来、带着球来':[two,leg[:,2],leg[:,3],np.abs(leg[:,1])],
 '⑤＋积分榜、战意（两队）':[both(xh[:,11:21],xa[:,11:21])], '⑥＋下一场、休息':[both(xh[:,:11],xa[:,:11])], '⑦＋杯赛还在不在':[both(xh[:,21:25],xa[:,21:25])], '⑧＋缺人（六列）':[both(ph,pa)],
 '⑨＋两队自己近来平几成':[lo(td[:,0])+lo(td[:,1])], '⑩＋赛事自己近来平几成':[lo(cd)], '⑪＋认识这两队多少':[seen.min(1),seen.max(1)], '⑫ ④⑪一起':[two,seen.min(1),seen.max(1)]}
ms=sorted(set(mon.tolist())); test=mon>='2024-01'; wk=day//7
def fit(G,y,o,pen):
    w=np.zeros(G.shape[1]); P=np.diag(pen)
    for _ in range(25):
        q=1/(1+np.exp(-(o+G@w))); g=G.T@(y-q)-P@w; s=np.linalg.solve((G*(q*(1-q))[:,None]).T@G+P,g); w+=s
        if np.abs(s).max()<1e-8: break
    return w
ll=lambda p:-(y*np.log(p)+(1-y)*np.log(1-p)); b0=ll(pd)
def ci(d,m):
    u,i=np.unique(wk[m],return_inverse=True); a=np.bincount(i,d[m]); n=np.bincount(i); r=np.random.default_rng(7).integers(0,len(u),(3000,len(u))); b=a[r].sum(1)/n[r].sum(1); return f'{100*d[m].mean():+.3f}（{100*np.quantile(b,.025):+.3f}, {100*np.quantile(b,.975):+.3f}）'
print('考',int(test.sum()),'场，联赛',int((test&L).sum()),'，非联赛',int((test&~L).sum())); keep={}
for ridge in (100.0,):
    for name,cols in sets.items():
        Q=np.column_stack(cols) if cols else np.zeros((N,0)); p=np.full(N,np.nan); last={}
        for g,part in (('联赛',L),('非联赛',~L)):
            for k,mn in enumerate(ms):
                if mn<'2024-01': continue
                a_=np.isin(mon,ms[:k])&part; b=(mon==mn)&part; mu,sd=(Q[a_].mean(0),Q[a_].std(0)) if Q.shape[1] else (0,1); sd=np.where(sd<1e-6,1,sd) if Q.shape[1] else 1
                G=np.column_stack([np.ones(a_.sum()),(Q[a_]-mu)/sd]); w=fit(G,y[a_],base[a_],np.r_[10.0,np.full(Q.shape[1],ridge)]); p[b]=1/(1+np.exp(-(base[b]+np.column_stack([np.ones(b.sum()),(Q[b]-mu)/sd])@w))); last[g]=w
        d=ll(np.where(test,p,pd))-b0; keep[name]=p
        print(f'{name:20s} 全部 {ci(d,test)}｜联赛 {ci(d,test&L)}｜非联赛 {ci(d,test&~L)}｜报平 联赛 {100*p[test&L].mean():.2f}（真 {100*y[test&L].mean():.2f}） 非联赛 {100*p[test&~L].mean():.2f}（真 {100*y[test&~L].mean():.2f}）')
print('挑最容易平的头几成，真平几成（2024-01 起）'); keep={'现在':pd,**keep}
for name,p in keep.items():
    s=[]
    for f in (.02,.05,.10,.20):
        q=p[test]; c=np.quantile(q,1-f); m=q>=c; s.append(f'头{100*f:.0f}% {100*y[test][m].mean():.1f}（报 {100*q[m].mean():.1f}）')
    print(f'  {name:20s}','；'.join(s))
np.savez_compressed(sys.argv[4],**{f'p{i}':p for i,p in enumerate(keep.values())},names=np.array(list(keep)))
