"""阵型、VAR 取消的进球、领先多久、上半场进球占比：对后面的场有没有信息。只用 2025-08-01 以前开球的场。
用法：python -B other_check.py <zucai.db>"""
import sys,json,sqlite3,collections,time,datetime as dt
import numpy as np, scipy.sparse as sp
from scipy.sparse.linalg import cg
t0=time.time(); D=collections.defaultdict
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
M={r[0]:r[1:] for r in db.execute("select m.match_id,m.league,m.home_team_id,m.away_team_id,m.kickoff_utc,r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals from matches m join results r on r.match_id=m.match_id where m.kickoff_utc>='2021' and m.kickoff_utc<'2025-08-01'")}
form={}
for m,s,f in db.execute("select match_id,side,max(formation) from match_lineups where role='team' and provider='apif' and formation is not null group by match_id,side"):
    try: v=[int(x) for x in f.split('-')]
    except ValueError: continue
    if sum(v)==10: form[(m,s)]=(v[0],v[-1])
canc=collections.Counter(); hasvar=set(); goals=D(list); hasev=set()
seen={}
for m,fx,side,key,ver,typ,det,el,ex in db.execute("select match_id,provider_fixture_id,side,record_key,version,event_type,detail,elapsed,extra from match_events where provider='apif' and event_type in ('Goal','Var')"):
    k=(fx,side,key)
    if k not in seen or seen[k][0]<ver: seen[k]=(ver,m,side,typ,(det or '').lower(),el)
for ver,m,side,typ,det,el in seen.values():
    hasev.add(m)
    if typ=='Var':
        hasvar.add(m)
        if 'goal cancelled' in det or 'disallowed' in det: canc[(m,side)]+=1
    elif det!='missed penalty' and el is not None and el<=90: goals[m].append((el,1 if side=='home' else -1))
rows=sorted((day(v[3]),k,v) for k,v in M.items()); n=len(rows); ko=np.array([r[0] for r in rows]); y={'总进球':np.array([r[2][4]+r[2][5] for r in rows],float),'净胜':np.array([r[2][4]-r[2][5] for r in rows],float)}
ix={}; f=lambda x:ix.setdefault(x,len(ix)); L=np.array([f(('L',r[2][0])) for r in rows]); h=np.array([f(('T',r[2][1])) for r in rows]); a=np.array([f(('T',r[2][2])) for r in rows]); P=len(ix); isL=np.zeros(P,bool); isL[np.unique(L)]=True
def solve(A,b):
    x,i=cg(A,b,rtol=1e-6,maxiter=2000); assert i==0; return x
months=[dt.datetime(2024+(7+i)//12,(7+i)%12+1,1,tzinfo=dt.timezone.utc).timestamp()/86400 for i in range(13)]
o=np.ones(n); r3=np.r_[np.arange(n),np.arange(n),np.arange(n)]
XS={'总进球':(sp.csr_matrix((np.r_[o,o,o],(r3,np.r_[L,h,a])),shape=(n,P)),20.),'净胜':(sp.csr_matrix((np.r_[o,o,-o],(r3,np.r_[L,h,a])),shape=(n,P)),3.)}
E={k:np.full(n,np.nan) for k in y}
for s,e in zip(months,months[1:]):
    tr=ko<s; te=(ko>=s)&(ko<e); w=np.exp(-np.log(2)*(s-ko[tr])/365)
    for k,(X,rt) in XS.items():
        A=X[tr]; mu=y[k][tr].mean() if k=='总进球' else 0; b=solve(A.T@sp.diags(w)@A+sp.diags(np.where(isL,.5,rt)),A.T@(w*(y[k][tr]-mu))); E[k][te]=y[k][te]-(X[te]@b+mu)
H=D(list); F=D(list)
def lead(m):
    g=sorted(goals.get(m,())); last=0; s=0; acc=0
    for el,v in g: acc+=s*(el-last); last=el; s+=v
    return (acc+s*(90-last))/90
for i,(k,m,v) in enumerate(rows):
    lg,hh,aa,_,hg,ag,h1,a1=v
    if not np.isnan(E['净胜'][i]):
        q=[H[hh][-20:],H[aa][-20:]]
        def side(fn,least=8):
            out=[]
            for z in q:
                x=[u for u in map(fn,z) if u is not None]; out.append(x if len(x)>=least else None)
            return out
        b=side(lambda u:u['f'] and u['f'][0]); 
        if all(b): F['后卫多了几个（近三场减近二十场）'].append(((np.mean(b[0][-3:])-np.mean(b[0]))-(np.mean(b[1][-3:])-np.mean(b[1])),(np.mean(b[0][-3:])-np.mean(b[0]))+(np.mean(b[1][-3:])-np.mean(b[1])),i)); F['平时几个后卫'].append((np.mean(b[0])-np.mean(b[1]),np.mean(b[0])+np.mean(b[1]),i))
        b=side(lambda u:u['f'] and u['f'][1])
        if all(b): F['平时几个前锋'].append((np.mean(b[0])-np.mean(b[1]),np.mean(b[0])+np.mean(b[1]),i))
        b=side(lambda u:u['c'])
        if all(b): F['被取消的进球（自己的减对手的）'].append((np.mean(b[0])-np.mean(b[1]),np.mean(b[0])+np.mean(b[1]),i))
        b=side(lambda u:u['d'])
        if all(b): F['领先的多少（按分钟摊，减去一半净胜球）'].append((np.mean(b[0])-np.mean(b[1]),0*1.0+np.mean(np.abs(b[0])),i))
    ev=m in hasev
    for t,s,o_,g in ((hh,'home','away',hg-ag),(aa,'away','home',ag-hg)):
        ld=lead(m)*(1 if s=='home' else -1) if ev else None
        H[t].append(dict(f=form.get((m,s)),c=(canc[(m,s)]-canc[(m,o_)]) if ev else None,d=ld-g/2 if ev else None))
for name,x in F.items():
    A=np.array(x); j=A[:,2].astype(int)
    for k,c in (('净胜',0),('总进球',1)):
        u=A[:,c]-A[:,c].mean(); z=E[k][j]
        if u@u==0: continue
        sl=u@z/(u@u); rr=z-z.mean()-sl*u; se=np.sqrt(rr@rr/(len(z)-2)/(u@u)); print(name,'→',k,'场',len(z),'sd',round(u.std(),3),'斜率',round(sl,3),'t',round(sl/se,1),'多解释',round(100*(1-rr@rr/((z-z.mean())@(z-z.mean()))),2),'%')
# 上半场占比：队的上半场进球占比（往赛事平均收）能不能说中以后的
S=D(list); LG=D(lambda:[0,0]); G=[]
for i,(k,m,v) in enumerate(rows):
    lg,hh,aa,_,hg,ag,h1,a1=v
    if h1 is None or a1 is None or h1>hg or a1>ag: continue
    p=(LG[lg][0]+45)/(LG[lg][1]+100)
    if k>=months[0] and hg+ag:
        u=[]
        for t in (hh,aa):
            z=S[t][-40:]; n1=sum(q[0] for q in z); n2=sum(q[1] for q in z); u.append((n1+100*p)/(n2+100)-p)
        G.append((u[0]+u[1],(h1+a1)-p*(hg+ag),(hg+ag)*p*(1-p)))
    LG[lg][0]+=h1+a1; LG[lg][1]+=hg+ag
    for t in (hh,aa): S[t].append((h1+a1,hg+ag))
G=np.array(G); x=G[:,0]; w=1/G[:,2]; yy=G[:,1]; nn=G[:,2]
sl=(x*yy).sum()/(x*x*nn*4).sum(); z=(x*yy).sum()/np.sqrt((x*x*nn).sum()); print('上半场占比：场',len(G),'两队合起来的偏 sd',round(x.std(),4),'t',round(z,1))
print(round(time.time()-t0),'秒')
