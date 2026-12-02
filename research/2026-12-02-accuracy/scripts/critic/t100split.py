import json, math, collections, random, sys
d=json.load(open(sys.argv[1]))
INTL={'欧国联','欧冠','欧罗巴','欧协联'}
def ll(p,k): return -math.log(max(p[k],1e-15))
def per(ko):
    k=ko[:10]
    return 'a:Jul-Aug' if k<'2026-09-01' else ('b:Sep-Oct(artifact)' if k<'2026-11-01' else 'c:Nov')
g=collections.defaultdict(list)
for r in d:
    if r['lg'] in INTL: continue
    few=r['hist']<10
    o=ll(r['o'],r['y']); e=ll(r['e'],r['y']); bl=ll([(a+b)/2 for a,b in zip(r['o'],r['e'])],r['y'])
    g[(per(r['ko']),few)].append((r['ko'][:10],e-o,bl-o))
def ci(v,reps=1000,seed=3301):
    wk=collections.defaultdict(list)
    for w,x in v: wk[w].append(x)
    keys=list(wk); rnd=random.Random(seed); ms=[]
    for _ in range(reps):
        s=n=0
        for _ in keys:
            vv=wk[rnd.choice(keys)]; s+=sum(vv); n+=len(vv)
        ms.append(s/n)
    ms.sort(); return ms[25], ms[975]
print('period, fewdata, n, Elo-DC [CI], blend-DC [CI]  (day-block bootstrap)')
for k in sorted(g):
    v=g[k]; n=len(v)
    e=[(w,x) for w,x,_ in v]; b=[(w,y) for w,_,y in v]
    lo,hi=ci(e); lo2,hi2=ci(b)
    print(k, n, '%+.4f [%+.3f,%+.3f]'%(sum(x for _,x in e)/n,lo,hi), '%+.4f [%+.3f,%+.3f]'%(sum(x for _,x in b)/n,lo2,hi2))
print('--- flatten tau=0.45 vs blend on few-data, by period')
def flat(p,t=0.45):
    q=[x**t for x in p]; s=sum(q); return [x/s for x in q]
h=collections.defaultdict(list)
for r in d:
    if r['lg'] in INTL or r['hist']>=10: continue
    o=ll(r['o'],r['y']); f=ll(flat(r['o']),r['y']); bl=ll([(a+b)/2 for a,b in zip(r['o'],r['e'])],r['y'])
    h[per(r['ko'])].append((r['ko'][:10], f-o, bl-o, bl-f))
for k in sorted(h):
    v=h[k]; n=len(v)
    for j,name in ((1,'flat-DC'),(2,'blend-DC'),(3,'blend-flat')):
        lo,hi=ci([(w,x[j]) for w,*_ in [(x[0],) for x in v] for x in [None]] if False else [(x[0],x[j]) for x in v])
        print(k, n, name, '%+.4f [%+.3f,%+.3f]'%(sum(x[j] for x in v)/n, lo, hi))
