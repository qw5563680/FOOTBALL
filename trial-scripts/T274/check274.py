"""另写一遍 T274 的两节（numpy，不用 exam_extras 的任何函数），和它写出来的 exam_extras.json 逐格对。只看 t148-v1。
用法：python -I check274.py <出口文件夹（exam_extras.json、matches.jsonl）> <库> <产物目录> <源码 src>"""
import json,sqlite3,sys,math,random
from collections import defaultdict
import numpy as np
out,db,folder,src=sys.argv[1:5]; sys.path.insert(0,src)
from zucai.predict.goal_pricing.same_level_form import competition_kind
rep=json.load(open(out+'/exam_extras.json',encoding='utf-8')); J=[json.loads(l) for l in open(out+'/matches.jsonl',encoding='utf-8')]; M='t148-v1'
def inv(o): s=1/o['h']+1/o['d']+1/o['a']; return {k:1/o[k]/s for k in 'hda'}
# 收盘平均价那把尺子：自己从库里取
con=sqlite3.connect('file:'+db+'?mode=ro&immutable=1',uri=True)
P={r['match_id']:r for r in map(json.loads,open(folder+'/predictions.jsonl',encoding='utf-8'))}
price={k:(h,d,a) for k,h,d,a in con.execute("SELECT match_id,h,d,a FROM closing_odds WHERE bookmaker='Avg' AND pool='had'") if h and d and a}
link=defaultdict(set); kick={}
for k,t,c in con.execute('SELECT match_id,kickoff_utc,counterpart_id FROM matches'):
    kick[k]=t
    if c: link[k].add(c); link[c].add(k)
import datetime as dt
def bj(s): 
    x=dt.datetime.fromisoformat(s.replace('Z','+00:00')); x=x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc); return (x+dt.timedelta(hours=8)).astimezone(dt.timezone.utc).date().isoformat() if x.tzinfo==dt.timezone.utc else (x.astimezone(dt.timezone.utc)+dt.timedelta(hours=8)).date().isoformat()
C=[]
for k,r in P.items():
    if k not in kick: continue
    for o in [k,*sorted(link[k])]:
        if o in price:
            h,d,a=price[o]; g=r['actual']; C.append(dict(match_id=k,day=bj(kick[k]),league=r['league'],result='h' if g['home_goals']>g['away_goals'] else 'a' if g['home_goals']<g['away_goals'] else 'd',probabilities={M:r['predictions'][M]['probabilities']['had'],'market':inv(dict(h=h,d=d,a=a))})); break
bad=0
def same(name,x,y,tol=1e-9):
    global bad
    ok=(x==y) if not isinstance(x,float) and not isinstance(y,float) else abs(x-y)<tol
    if not ok: bad+=1; print('不一样',name,x,y)
def first(p,r):
    top=max(p.values()); n=[k for k in p if p[k]==top]; return (r in n)/len(n)
def span(cells,stat,draws=2000):
    days=sorted(cells); rng=random.Random(3301); v=sorted(stat([cells[days[int(rng.random()*len(days))]] if False else rng.choice([cells[d] for d in days]) for _ in days]) for _ in range(draws)); return v[50],v[-51]
def line(ps):
    f=np.array([1.0])
    for p in ps: f=np.convolve(f,[1-p,p])
    tail=np.cumsum(f[::-1])[::-1]; w=np.flatnonzero(tail<0.05); return int(w[0]) if len(w) else len(ps)+1
for key,G in (('jc',J),('closing',C)):
    a=rep['draws'][key]; same(key+'场数',a['matches'],len(G)); same(key+'平',a['draws'],sum(g['result']=='d' for g in G)); same(key+'天',a['days'],len({g['day'] for g in G}))
    for row in a['lines']:
        s=row['source']; X=[g for g in G if g['probabilities'][s]['d']>=row['way']-1e-13]
        same(f'{key}过{row["way"]}{s}场',row['matches'],len(X)); same('平',row['draws'],sum(g['result']=='d' for g in X)); same('自己',row['expected_own'],float(np.sum([g['probabilities'][s]['d'] for g in X]))); same('赔率',row['expected_market'],float(np.sum([g['probabilities']['market']['d'] for g in X]))); same('首选',row['first_choice'],float(sum(first(g['probabilities'][s],g['result']) for g in X)))
        if 'threshold' in row: same('线',row['threshold'],line([g['probabilities']['market']['d'] for g in X])); print(key,'过',row['way'],'线',row['threshold'])
    n=round(len(G)/20); top={s:{g['match_id']:g for g in sorted(G,key=lambda g:(-g['probabilities'][s]['d'],g['match_id']))[:n]} for s in (M,'market')}
    for row in a['equal']: same(key+'一样多',(row['matches'],row['draws']),(n,sum(g['result']=='d' for g in top[row['source']].values())))
    (c,)=a['comparisons']; cells={g['day']:0 for g in G}
    for s,sg in ((M,1),('market',-1)):
        for g in top[s].values(): cells[g['day']]+=sg*(g['result']=='d')
    same(key+'差',c['difference'],sum(cells.values())); same(key+'一样的',c['overlap'],len(set(top[M])&set(top['market']))); same(key+'范围',tuple(c['interval']),span(cells,sum))
def gap(rows):
    d=defaultdict(lambda:[0.0,0])
    for day,x,y in rows: d[day][0]+=math.log(y)-math.log(x); d[day][1]+=1
    m=100*sum(v[0] for v in d.values())/sum(v[1] for v in d.values()); return m,span({k:tuple(v) for k,v in d.items()},lambda z:100*math.fsum(q[0] for q in z)/sum(q[1] for q in z))
two=lambda p,r: p['d'] if r=='d' else p['h']+p['a']
(s,)=rep['draws']['senses']; m,r=gap([(g['day'],two(g['probabilities'][M],g['result']),two(g['probabilities']['market'],g['result'])) for g in J]); same('平不平',s['difference'],m,1e-6); same('平不平低',s['interval'][0],r[0],1e-6); same('平不平高',s['interval'][1],r[1],1e-6)
for row in rep['kinds']:
    X=[g for g in J if competition_kind(g['league'])==row['kind']]; same(row['kind'],row['matches'],len(X)); m,r=gap([(g['day'],g['probabilities'][M][g['result']],g['probabilities']['market'][g['result']]) for g in X]); same(row['kind']+'差',row['difference'],m,1e-6); same('低',row['interval'][0],r[0],1e-6); same('高',row['interval'][1],r[1],1e-6)
    for i,z in enumerate((M,'market')): same('猜中',row['hits'][i],float(sum(first(g['probabilities'][z],g['result']) for g in X)))
    same(row['kind']+'真平',row['draws'],sum(g['result']=='d' for g in X))
    for i,z in enumerate((M,'market')): same('预计平',row['expected'][i],float(np.sum([g['probabilities'][z]['d'] for g in X])))
print('对完，不一样的格',bad)
