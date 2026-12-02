import json, math, collections, random, sys
recs=json.load(open(sys.argv[1]))
TAU=0.45
def ll(p,k): return -math.log(max(p[k],1e-15))
def flat(p,t):
    q=[x**t for x in p]; s=sum(q); return [x/s for x in q]
def period(r):
    k=r['kickoff'][:10]
    if r['season'] in ('2627',) or r['season']=='2026':
        if k<'2026-09-01': return r['season']+'-pre09'
        if k<'2026-11-01': return r['season']+'-0910(artifact)'
        return r['season']+'-11+'
    return r['season']
g=collections.defaultdict(lambda:[0,0.0,0,0.0,[]])
for r in recs:
    few = r['histlg365_min']<10
    d = ll(flat(r['m_p'],TAU),r['actual'])-ll(r['m_p'],r['actual']) if few else 0.0
    key=period(r)
    g[key][0]+=1; g[key][1]+=d
    if few:
        g[key][2]+=1; g[key][3]+=d; g[key][4].append((r['week'][0]*100+r['week'][1], d))
def ci(pairs, reps=1000, seed=3301):
    if not pairs: return (float('nan'),)*2
    wk=collections.defaultdict(list)
    for w,d in pairs: wk[w].append(d)
    keys=list(wk); rnd=random.Random(seed); ms=[]
    for _ in range(reps):
        s=0;n=0
        for _ in keys:
            v=wk[rnd.choice(keys)]; s+=sum(v); n+=len(v)
        ms.append(s/n)
    ms.sort(); return ms[int(0.025*reps)], ms[int(0.975*reps)]
print('period, n_all, few_n, few_share, mean_gain_on_few [CI], gain_per_all')
for k in sorted(g):
    n,s,fn,fs,pairs=g[k]
    lo,hi=ci(pairs) if fn else (float('nan'),float('nan'))
    print(f"{k:22s} {n:5d} {fn:4d} {fn/n:6.1%}  few {fs/fn if fn else float('nan'):+.4f} [{lo:+.3f},{hi:+.3f}]  all {s/n:+.4f}")
# model-vs-closing gap by period for few-data matches
print('--- gap model-closing on few-data / non-few by period')
h=collections.defaultdict(lambda:[0,0.0,0,0.0])
for r in recs:
    key=period(r); few=r['histlg365_min']<10
    gap=r['m_ll']-r['k_ll']
    if few: h[key][0]+=1; h[key][1]+=gap
    else: h[key][2]+=1; h[key][3]+=gap
for k in sorted(h):
    a,b,c2,d=h[k]
    print(f"{k:22s} few {a:4d} gap {b/max(a,1):+.3f}   nonfew {c2:5d} gap {d/max(c2,1):+.4f}")
