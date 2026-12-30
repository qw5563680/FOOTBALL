"""两回合的第二场，最后定的认法：同一赛事（不是联赛）、同一个轮次名（不是「…- 3」那种编号轮）、主客倒过来、隔 1 到 40 天、头一场分出了胜负。
没有轮次名的只有欧冠（football-data 那边的行），9 到 12 月的当小组赛不算，别的月份算。tie.py <table> <rounds.jsonl> <y3.npz> <出口 tie.npz> <M.npz>"""
import json,re,sys
from collections import Counter
import numpy as np
T=np.load(sys.argv[1]); Y=np.load(sys.argv[3]); h,a,ok=Y['h'],Y['a'],Y['ok']; rn={}
for line in open(sys.argv[2],encoding='utf-8'):
    r=json.loads(line)
    if r[3] and r[0] not in rn: rn[r[0]]=r[3]
M=T['match']; lab=np.array([rn.get(m,'') for m in M]); end=np.array([bool(re.search(r'-\s*\d+\s*$|friendl',x.lower())) for x in lab]); D=T['day'].astype('datetime64[D]').astype(int); mon=T['day'].astype('datetime64[M]').astype(int)%12+1
lg=T['league'].astype(bool)[::2]; H,A,C=T['home'],T['away'],T['competition']; n=len(D); last={}; tie=np.zeros(n,int); prev=np.full(n,-1); o=np.argsort(D,kind='stable'); i=0
while i<n:
    j=i
    while j<n and D[o[j]]==D[o[i]]: j+=1
    for m in o[i:j]:
        if lg[m]: continue
        p=last.get((C[m],A[m],H[m]))
        if p is None or not 0<D[m]-D[p]<=40 or lab[m]!=lab[p] or end[m]: continue
        if lab[m]=='' and mon[m] in (9,10,11,12): continue
        prev[m]=p; tie[m]=1+int(ok[p] and h[p]!=a[p])   # 1 头一场打平或记错队，2 头一场分出了胜负
    for m in o[i:j]: last[(C[m],H[m],A[m])]=m
    i=j
print('两回合的第二场',int((tie>0).sum()),'｜头一场分出胜负',int((tie==2).sum()),'｜没有轮次名的',int(((lab=='')&(tie>0)).sum())); print(Counter(re.sub(r'\d+','N',x) for x in lab[tie==2]).most_common(16)); print(Counter(C[tie==2].tolist()).most_common(24))
np.savez_compressed(sys.argv[4],tie=tie,prev=prev,lab=lab)
Z=np.load(sys.argv[5]); idx=Z['idx']; y=(h==a)[idx].astype(float); t=tie[idx]; use=ok[idx]; half=np.array([x[:4]+('上' if x[5:7]<'07' else '下') for x in Z['mon']])
def show(name,m):
    m=m&use; k=int(m.sum())
    if k<15: return
    q=y[m].mean(); print(f'  {name:<20}{k:5d} 场 真平 {100*q:5.1f} 报 {100*Z["pd"][m].mean():5.1f} ±{196*np.sqrt(q*(1-q)/k):4.1f}')
show('头一场分出胜负',t==2); show('头一场打平',t==1)
for s in sorted(set(half)): show(s,(t==2)&(half==s))
lead=np.abs(np.where(prev[idx]>=0,h[prev[idx]]-a[prev[idx]],0)); show('差一个球',(t==2)&(lead==1)); show('差两个以上',(t==2)&(lead>=2))
for c,_ in Counter(C[idx][t==2].tolist()).most_common(12): show(c,(t==2)&(C[idx]==c))
Hh,Aa=h[idx],a[idx]; g=(t==2)&use; print('  比分格子 实际/报：',' '.join(f'{k}:{k} {int(((Hh==k)&(Aa==k)&g).sum())}/{Z["M"][g,k,k].sum():.1f}' for k in range(4)))
