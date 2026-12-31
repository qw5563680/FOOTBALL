"""裁判值不值得放进模型：拿 2023-01 到 2025-07 每月往前学的预测，攒每个裁判执法过的比赛比预测多进几个、主队多占几分，再用到下一个月。只看 2025 年 8 月以前。"""
import json,glob,sys,re,unicodedata,collections as C
import numpy as np
S=sys.argv[1]; rng=np.random.default_rng(263)
t=np.load(S+'/t2632/table.npz',allow_pickle=False); match,day,truth,comp=t['match'],t['day'],t['truth'].reshape(-1,2),t['competition']
def key(n):
    if not n: return None
    n=unicodedata.normalize('NFKD',n.split(',')[0]); n=''.join(c for c in n if not unicodedata.combining(c)).lower().replace('ø','o').replace('ł','l')
    w=[x for x in re.split(r'[\s.]+',n) if x]
    return (w[0][0]+' '+w[-1]) if len(w)>1 else (w[0] if w else None)
who={}
for f in glob.glob(S+'/ref/o/*.jsonl'):
    for l in open(f,encoding='utf-8'):
        r=json.loads(l)
        if r[5]: who['apif:%d'%r[0]]=r[5]
for l in open(S+'/acc572/d/idx.jsonl',encoding='utf-8'):
    r=json.loads(l)
    if r[3]:
        v=next((x for x in r if isinstance(x,str) and x.startswith('{') and '"fixture": {"fixture"' in x),None)
        if v:
            n=json.loads(v)['fixture']['fixture'].get('referee')
            if n: who.setdefault(r[3],n)
for f in glob.glob(S+'/acc572/raw/raw/api-football/*/stats-fixtures_*.json'): pass
name=[(k+'|'+c if (k:=key(who.get(m))) else None) for m,c in zip(match,comp)]   # 同名的按赛事分开算
if len(sys.argv)>2 and sys.argv[2]=='打乱':
    q=np.random.default_rng(7); byl=C.defaultdict(list)
    for i,(n,c) in enumerate(zip(name,comp)):
        if n: byl[c,str(day[i])[:4]].append(i)
    for v in byl.values():
        z=[name[i] for i in v]; q.shuffle(z)
        for i,n in zip(v,z): name[i]=n
code={n:i for i,n in enumerate(sorted({n for n in name if n}))}; ref=np.array([code.get(n,-1) for n in name])
lgcode={n:i for i,n in enumerate(sorted(set(comp)))}; lg=np.array([lgcode[c] for c in comp])
rows=[];mu=[];sh=[]
for f in sorted(glob.glob(S+'/groups/walk/*.npz')):
    w=np.load(f); i=w['take'][w['new']]; off=w['offset'][w['new']].astype(float); lev=w['level'][w['new']].astype(float)[:,None]; st,rho=w['shape']
    rows.append(i); mu.append(np.exp(lev+st*(off-lev))); sh.append(np.full(len(i),rho))
rows=np.concatenate(rows); mu=np.concatenate(mu); rho=np.concatenate(sh); y=truth[rows]; d=day[rows]; R=ref[rows]; G=lg[rows]; mon=d.astype('datetime64[M]')
print(len(rows),'场，有裁判名',(R>=0).sum(),'；裁判',len(code),'；',d.min(),d.max())
fact=np.cumprod(np.r_[1.,np.arange(1,10)])
H,A=np.meshgrid(np.arange(10),np.arange(10),indexing='ij')
def table(m,rho):
    p=np.exp(-m[:,:1])*m[:,:1]**np.arange(10)/fact; q=np.exp(-m[:,1:])*m[:,1:]**np.arange(10)/fact; x=p[:,:,None]*q[:,None,:]
    h,a=m[:,0],m[:,1]; x[:,0,0]*=1-h*a*rho; x[:,0,1]*=1+h*rho; x[:,1,0]*=1+a*rho; x[:,1,1]*=1-rho
    return x/x.sum((1,2),keepdims=True)
win=[(1,0),(2,0),(2,1),(3,0),(3,1),(3,2),(4,0),(4,1),(4,2),(5,0),(5,1),(5,2)]; cls=np.empty((10,10),int)
for h in range(10):
    for a in range(10): cls[h,a]=(win.index((h,a)) if (h,a) in win else 12) if h>a else (13+(h if h<4 else 4)) if h==a else 18+(win.index((a,h)) if (a,h) in win else 12)
def loss(m,rho,y):
    x=table(m,rho); k=np.arange(len(m)); yy=np.minimum(y,9); c=np.zeros((len(m),31))
    for j in range(31): c[:,j]=x[:,cls==j].sum(1)
    w=np.stack([x[:,H>A].sum(1),x[:,H==A].sum(1),x[:,H<A].sum(1)],1); r=np.where(y[:,0]>y[:,1],0,np.where(y[:,0]==y[:,1],1,2))
    return -np.log(w[k,r]),-np.log(c[k,cls[yy[:,0],yy[:,1]]]),w.argmax(1)==r,w
def effect(group,n,m,y,sg,sh):
    ok=group>=0; g=np.zeros(n); h=np.zeros(n); b=lambda v:np.bincount(group[ok],v[ok],n)
    Yh,Ya,Eh,Ea=b(y[:,0]),b(y[:,1]),b(m[:,0]),b(m[:,1]); pg=1/sg**2 if sg else 1e12; ph=1/sh**2 if sh else 1e12
    for _ in range(8):
        a,c=Eh*np.exp(g+h),Ea*np.exp(g-h); u=Yh-a+Ya-c-g*pg; v=Yh-a-Ya+c-h*ph; J=a+c+pg; K=a+c+ph; X=a-c; D=J*K-X*X; g,h=g+(K*u-X*v)/D,h+(J*v-X*u)/D
    return g,h,np.bincount(group[ok],minlength=n)
test=mon>=np.datetime64('2024-01'); months=np.unique(mon[test])
def run(sg,sh,only=None):
    out=mu.copy(); lgonly=mu.copy(); seen=np.zeros(len(mu),int)
    for M in months:
        a,b=mon<M,mon==M
        g,h,_=effect(G[a],len(lgcode),mu[a],y[a],.05,.05); adj=lambda q:mu[q]*np.exp(np.stack([g[G[q]]+h[G[q]],g[G[q]]-h[G[q]]],1)); ma,mb=adj(a),adj(b); lgonly[b]=mb
        r=R[a]; e,f,n=effect(r,len(code),ma,y[a],sg,sh); k=R[b]; ok=k>=0; s=np.zeros((b.sum(),2)); s[ok]=np.stack([e[k[ok]]+f[k[ok]],e[k[ok]]-f[k[ok]]],1); out[b]=mb*np.exp(s); z=np.zeros(b.sum(),int); z[ok]=n[k[ok]]; seen[b]=z
    return lgonly,out,seen
wk=d.astype('datetime64[W]')
def span(v,pick):
    u,inv=np.unique(wk[pick],return_inverse=True); s=np.bincount(inv,v[pick]); c=np.bincount(inv); q=rng.integers(0,len(u),(2000,len(u))); x=s[q].sum(1)/c[q].sum(1); return v[pick].mean()*100,*np.percentile(x,[2.5,97.5])*100
base=None
big=np.isin(comp[rows],['英超','西甲','意甲','德甲','法甲','英冠']); print('五大联赛和英冠',(test&big&(R>=0)).sum())
for sg,sh in ((.02,.0),(.03,.0),(.05,.0),(.0,.02),(.0,.03),(.0,.05),(.03,.03)):
    L,O,seen=run(sg,sh); 
    if base is None: base=[np.full(len(mu),np.nan) for _ in range(3)]; a,b,c,_=loss(L[test],rho[test],y[test]); base[0][test],base[1][test],base[2][test]=a,b,c
    a,b,c,w=loss(O[test],rho[test],y[test]); x=[np.zeros(len(mu)) for _ in range(3)]; x[0][test]=a-base[0][test]; x[1][test]=b-base[1][test]; x[2][test]=c.astype(float)-base[2][test]
    txt=[]
    for nm,p in (('有裁判名',test&(R>=0)),('以前执法过 20 场以上',test&(seen>=20)),('五大联赛和英冠',test&big&(R>=0))): txt.append(f"{nm} {p.sum()} 场：胜平负 {'%+.3f (%+.3f, %+.3f)'%span(x[0],p)} | 比分 {'%+.3f (%+.3f, %+.3f)'%span(x[1],p)} | 首选多中 {int(x[2][p].sum())}")
    move=np.abs(O[test]/L[test]-1).max(1); print(f'进球 {sg} 主场 {sh} ｜','；'.join(txt),f'｜进球数最多改 {move.max()*100:.0f}%，平均 {move.mean()*100:.1f}%',flush=True)
