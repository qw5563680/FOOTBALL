"""改前改后都从同一份底子出（b10.py 存的 hda）：报平多少、首选换几场、过 29 的几场、半年一段、两回合第二场、和收盘平均赔率比。赔率只拿来对照。
final275.py <B10.npz> <M.npz> <y3b.npz> <tieb.npz> <A.npz>"""
import sys
import numpy as np
P,M,Y,K,A=({k:v for k,v in np.load(p,allow_pickle=True).items() if k!='M'} for p in sys.argv[1:])
idx=P['idx']; old,new=P['hda'][:,0],P['hda'][:,1]; pos={int(i):j for j,i in enumerate(M['idx'])}; at=np.array([pos[int(i)] for i in idx]); L=M['L'][at]; mon=M['mon'][at]; wk=M['day'][at]//7
h,a=Y['h'][idx],Y['a'][idx]; r=np.where(h>a,0,np.where(h==a,1,2)); y=r==1; two=(K['tie'][idx]==2)&~L
def ci(d,k):
    u,i=np.unique(wk[k],return_inverse=True); x=np.bincount(i,d[k]); n=np.bincount(i); g=np.random.default_rng(7).integers(0,len(u),(3000,len(u))); b=x[g].sum(1)/n[g].sum(1); return f'{100*d[k].mean():+.3f}（{100*np.quantile(b,.025):+.3f}, {100*np.quantile(b,.975):+.3f}）'
def show(tag,k):
    for name,q in (('改前',old),('改后',new)):
        p,z=q[k],r[k]; pick=p.argmax(1); d=p[:,1]
        print(tag,name,int(k.sum()),'场｜真平 %.2f 报 %.2f'%(100*y[k].mean(),100*d.mean()),'｜首选平',int((pick==1).sum()),'中',int(((pick==1)&(z==1)).sum()),'｜首选中',int((pick==z).sum()),'｜',*(f'过{100*c:.0f}：{int((d>=c).sum())} 场，报 {d[d>=c].sum():.1f}，真平 {int((z[d>=c]==1).sum())}，首选中 {int((pick==z)[d>=c].sum())}；' for c in (.28,.29,.30)))
    print(tag,'首选换了',int((old[k].argmax(1)!=new[k].argmax(1)).sum()),'场｜平动了',np.round(100*np.quantile((new-old)[k,1],[0,.05,.5,.95,1]),2),'平均',round(100*(new-old)[k,1].mean(),2),'｜主客里动得多的那个 最多',round(100*np.abs((new-old)[k][:,[0,2]]).max(),2),'平均',round(100*np.abs((new-old)[k][:,[0,2]]).max(1).mean(),2))
show('联赛',L); show('两回合第二场（头一场分出胜负）',two); show('全部',np.ones(len(L),bool))
for lo,hi in (('2024-01','2024-06'),('2024-07','2024-12'),('2025-01','2025-07')):
    k=L&(mon>=lo)&(mon<=hi); print('联赛',lo,hi,int(k.sum()),'真 %.2f 改前 %.2f 改后 %.2f'%(100*y[k].mean(),100*old[k,1].mean(),100*new[k,1].mean()))
q=np.full(old.shape,np.nan); o={int(i):k for k,i in enumerate(A['idx'])}; j=np.array([o.get(int(i),-1) for i in idx]); q[j>=0]=1/A['odds_Avg'][j[j>=0]]; q/=q.sum(1,keepdims=True); k=np.isfinite(q[:,0])&L; q=np.nan_to_num(q,nan=.3)
two_=lambda p:-np.where(y,np.log(p[:,1]),np.log(1-p[:,1])); three=lambda p:-np.log(p[np.arange(len(p)),r])
print('有收盘平均赔率的联赛',int(k.sum()),'场 真平 %.2f 改前报 %.2f 改后报 %.2f 赔率报 %.2f'%tuple(100*v[k].mean() for v in (y,old[:,1],new[:,1],q[:,1])))
print('  平不平，每百场多亏：改前−赔率',ci(two_(old)-two_(q),k),'改后−赔率',ci(two_(new)-two_(q),k),'改后−改前',ci(two_(new)-two_(old),k))
print('  胜平负，每百场多亏：改前−赔率',ci(three(old)-three(q),k),'改后−赔率',ci(three(new)-three(q),k),'改后−改前',ci(three(new)-three(old),k))
