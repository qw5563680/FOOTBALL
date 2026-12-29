"""裁判：他吹过的场，进球比平常多不多、主队占便宜不占，对后面的场有没有信息。只用 2025-08-01 以前开球的场。
用法：python -B ref_check.py <zucai.db> <pages.jsonl>"""
import sys,json,sqlite3,collections,unicodedata,time,datetime as dt
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
t0=time.time(); D=collections.defaultdict
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
M={r[0]:r[1:] for r in db.execute("select m.match_id,m.league,m.home_team_id,m.away_team_id,m.kickoff_utc,r.home_goals,r.away_goals from matches m join results r on r.match_id=m.match_id")}
fx={}
for m in M:
    if m.startswith('apif:'): fx[m[5:]]=m
for f,m in db.execute("select distinct provider_fixture_id,match_id from match_lineups where role='team' and provider='apif'"): fx.setdefault(f,m)
def key(n,country):
    n=''.join(c for c in unicodedata.normalize('NFKD',n.split(',')[0]) if not unicodedata.combining(c)).lower().replace('.',' ').split()
    return (n[-1],n[0][0],country) if n else None
ref={}
for l in open(sys.argv[2],encoding='utf8'):
    r=json.loads(l)
    if r[8] and str(r[0]) in fx: ref[fx[str(r[0])]]=key(r[8],r[3])
print('有裁判的场',len(ref),'裁判',len(set(ref.values())),round(time.time()-t0))
rows=sorted((day(v[3]),k,v) for k,v in M.items() if '2021-01-01'<v[3]<'2025-08-01'); n=len(rows)
ko=np.array([r[0] for r in rows]); tot=np.array([r[2][4]+r[2][5] for r in rows],float); gd=np.array([r[2][4]-r[2][5] for r in rows],float)
ix={}; f=lambda x:ix.setdefault(x,len(ix)); L=np.array([f(('L',r[2][0])) for r in rows]); h=np.array([f(('T',r[2][1])) for r in rows]); a=np.array([f(('T',r[2][2])) for r in rows]); P=len(ix)
isL=np.zeros(P,bool); isL[np.unique(L)]=True
def solve(A,b):
    x,i=cg(A,b,rtol=1e-6,maxiter=2000); assert i==0; return x
months=[dt.datetime(2022+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(37)]
eT=np.full(n,np.nan); eG=np.full(n,np.nan); o=np.ones(n)
XT=sp.csr_matrix((np.r_[o,o,o],(np.r_[np.arange(n)]*1 if False else np.r_[np.arange(n),np.arange(n),np.arange(n)],np.r_[L,h,a])),shape=(n,P)); XG=sp.csr_matrix((np.r_[o,o,-o],(np.r_[np.arange(n),np.arange(n),np.arange(n)],np.r_[L,h,a])),shape=(n,P))
for s,e in zip(months,months[1:]):
    tr=ko<s; te=(ko>=s)&(ko<e); w=np.exp(-np.log(2)*(s-ko[tr])/365)
    for X,y,out,rt in ((XT,tot,eT,20.),(XG,gd,eG,3.)):
        A=X[tr]; b=solve(A.T@sp.diags(w)@A+sp.diags(np.where(isL,.5,rt)),A.T@(w*(y[tr]-(y[tr].mean() if X is XT else 0)))); out[te]=y[te]-(X[te]@b+(y[tr].mean() if X is XT else 0))
print('底子算完',round(time.time()-t0))
hist=D(list); F=[]
for i,(k,m,v) in enumerate(rows):
    r=ref.get(m)
    if r is None or np.isnan(eT[i]): continue
    if ko[i]>=months[24] and len(hist[r])>=20:
        q=np.array(hist[r]); K=60; F.append((len(q)/(len(q)+K)*q[:,0].mean(),len(q)/(len(q)+K)*q[:,1].mean(),eT[i],eG[i],len(q)))
    hist[r].append((eT[i],eG[i]))
F=np.array(F); print('2024-08 到 2025-07，裁判以前吹过二十场以上的场',len(F),'平均吹过',round(F[:,4].mean()))
for name,x,y in (('总进球',F[:,0],F[:,2]),('主队净胜',F[:,1],F[:,3])):
    c=x-x.mean(); sl=c@y/(c@c); rr=y-y.mean()-sl*c; se=np.sqrt(rr@rr/(len(x)-2)/(c@c)); print(name,'裁判的偏 sd',round(x.std(),3),'斜率',round(sl,2),'t',round(sl/se,1),'多解释',round(100*(1-rr@rr/((y-y.mean())@(y-y.mean()))),2),'%')
print(round(time.time()-t0),'秒')
