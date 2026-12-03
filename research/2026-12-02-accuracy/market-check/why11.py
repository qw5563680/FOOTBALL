import json, pickle, subprocess, collections, math
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
scored=[json.loads(l) for l in open(f"{SP}/scored.jsonl")]
key={(s['match_id'],s['generated_utc']):s for s in scored if s['model_name']=='dixon-coles'}
cache={}
def frow(r):
    s=key[(r['match_id'],r['gen'])]
    p=s['forecast_path']
    if p not in cache: cache[p]=json.loads(subprocess.run(["git","-C","/home/user/FOOTBALL","show",f"FETCH_HEAD:{p}"],capture_output=True).stdout)
    return [x for x in cache[p]['predictions'] if x['match_id']==r['match_id']][0]
R=[r for r in recs if r['kcrs']]
top=lambda d:max(d,key=d.get)
rank=lambda d:sorted(d.items(),key=lambda kv:-kv[1])
m11=[r for r in R if top(r['mcrs'])=='1:1']
print(f"比分 289 场；模型首选 1:1 {len(m11)} 场，竞彩首选 1:1 {sum(top(r['kcrs'])=='1:1' for r in R)} 场；实际 1:1 {sum(r['actual_crs']=='1:1' for r in R)} 场")
gap=[rank(r['mcrs'])[0][1]-rank(r['mcrs'])[1][1] for r in m11]
print(f"模型首选 1:1 时：1:1 平均 {np.mean([r['mcrs']['1:1'] for r in m11]):.1%}，第二名平均 {np.mean([rank(r['mcrs'])[1][1] for r in m11]):.1%}，领先 <2 个百分点的 {sum(g<0.02 for g in gap)}/{len(m11)}")
print("  第二名是:",collections.Counter(rank(r['mcrs'])[1][0] for r in m11).most_common(5))
print("  同场竞彩首选:",collections.Counter(top(r['kcrs']) for r in m11).most_common(5))
print("  同场实际比分:",collections.Counter(r['actual_crs'] for r in m11).most_common(8))
# 1X2 of those matches
print(f"  这些场模型胜平负平均：主 {np.mean([r['m1x2']['h'] for r in m11]):.1%} 平 {np.mean([r['m1x2']['d'] for r in m11]):.1%} 客 {np.mean([r['m1x2']['a'] for r in m11]):.1%}")
# lambdas and rho
lam=[];rhos=[]
for r in R:
    f=frow(r); ts=f.get('team_strengths') or {}; md=f.get('metadata') or {}
    lh,la=ts.get('home_expected_goals'),ts.get('away_expected_goals')
    rho=md.get('rho_after', md.get('rho'))
    r['lh'],r['la'],r['rho']=lh,la,rho
    if rho is not None: rhos.append(rho)
L=[r for r in R if r['lh']]
print(f"\n有预期进球数的 {len(L)} 场")
def region(lh,la):
    return f"主{'<1' if lh<1 else ('1-2' if lh<2 else '≥2')} 客{'<1' if la<1 else ('1-2' if la<2 else '≥2')}"
print(" 模型预期进球所在区间:",collections.Counter(region(r['lh'],r['la']) for r in L).most_common(9))
print(" 其中模型首选1:1的区间:",collections.Counter(region(r['lh'],r['la']) for r in L if top(r['mcrs'])=='1:1').most_common(6))
print(f" rho 分布：中位 {np.median(rhos):.3f}，范围 {min(rhos):.3f}..{max(rhos):.3f}，n={len(rhos)}")
# example: model picks 1:1, market picks 2:1 or 1:2, with lambdas
ex=[r for r in L if top(r['mcrs'])=='1:1' and top(r['kcrs']) in ('2:1','1:2')]
print(f"\n模型首选1:1、竞彩首选2:1或1:2的有λ场次 {len(ex)}")
for r in ex[:6]:
    f=frow(r)
    print(r['match_id'],f['home'],'v',f['away'],r['league'],f"λ {r['lh']:.2f}-{r['la']:.2f}",'模型前三',[(k,round(v,3)) for k,v in rank(r['mcrs'])[:3]],'竞彩前三',[(k,round(v,3)) for k,v in rank(r['kcrs'])[:3]],'实际',r['actual_crs'])

print("\n=== 去掉 rho 的小比分修正后，模型首选还是不是 1:1（有 λ 和 rho 的场次）===")
flip=0; n11=0; ex2=[]
for r in L:
    if r['rho'] is None: continue
    rho=r['rho']; lh,la=r['lh'],r['la']
    d=dict(r['mcrs'])
    tau={'0:0':1-lh*la*rho,'0:1':1+lh*rho,'1:0':1+la*rho,'1:1':1-rho}
    for k,t in tau.items():
        if t>0: d[k]=d[k]/t
    z=sum(d.values()); d={k:v/z for k,v in d.items()}
    if top(r['mcrs'])=='1:1':
        n11+=1
        if top(d)!='1:1': flip+=1; ex2.append((r['match_id'],round(rho,3),top(d)))
print(f"模型首选 1:1 的 {n11} 场里，去掉 rho 修正后不再首选 1:1 的 {flip} 场；例:",ex2[:5])
# plain Poisson illustration
def pois(l,k): return math.exp(-l)*l**k/math.factorial(k)
for lh,la in [(1.5,1.1),(1.8,1.2),(2.1,1.2),(2.4,0.9)]:
    S={f"{i}:{j}":pois(lh,i)*pois(la,j) for i in range(8) for j in range(8)}
    rk=sorted(S.items(),key=lambda kv:-kv[1])[:3]
    hw=sum(v for k,v in S.items() if int(k[0])>int(k[2])); dr=sum(v for k,v in S.items() if k[0]==k[2])
    print(f"预期 {lh}-{la}: 前三 {[(k,round(v*100,1)) for k,v in rk]}  主胜合计 {hw*100:.0f}% 平局合计 {dr*100:.0f}%")
