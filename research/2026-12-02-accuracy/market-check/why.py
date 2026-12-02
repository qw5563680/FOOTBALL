import pickle, math, collections, sqlite3
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
R=[r for r in recs if r['kcrs']]
n=len(R)
print("比分：每个比分 模型平均给的概率 / 竞彩平均给的概率 / 实际出现比例（%d 场）"%n)
cats=['0:0','1:0','0:1','1:1','2:0','0:2','2:1','1:2','2:2','3:0','0:3','3:1','1:3','3:2','2:3','3:3']
for c in cats+['5+','away_other','draw_other']:
    m=np.mean([r['mcrs'].get(c,0) for r in R]); k=np.mean([r['kcrs'].get(c,0) for r in R]); a=sum(r['actual_crs']==c for r in R)/n
    print(f" {c:>10}: 模型 {m:6.1%}  竞彩 {k:6.1%}  实际 {a:6.1%} ({sum(r['actual_crs']==c for r in R)})")
# 1:1 as model top pick
t11=[r for r in R if max(r['mcrs'],key=r['mcrs'].get)=='1:1']
print(f"\n模型首选 1:1 的 {len(t11)} 场：实际 1:1 {sum(r['actual_crs']=='1:1' for r in t11)} 场；模型给 1:1 平均 {np.mean([r['mcrs']['1:1'] for r in t11]):.1%}，竞彩给 1:1 平均 {np.mean([r['kcrs']['1:1'] for r in t11]):.1%}")
# total goals
def tg_model(r):
    # recompute from crs categories approximately: use explicit scores; others approx
    d=collections.Counter()
    for c,p in r['mcrs'].items():
        if ':' in c: h,a=map(int,c.split(':')); d[min(h+a,7)]+=p
        else: d['other']+=p
    return d
mt=np.mean([sum((int(c.split(':')[0])+int(c.split(':')[1]))*p for c,p in r['mcrs'].items() if ':' in c) for r in R])
at=np.mean([r['ft'][0]+r['ft'][1] for r in R])
print(f"\n平均每场进球：实际 {at:.2f}；模型（只算明列比分，略低估）{mt:.2f}")
# use score matrix expectation via team_strengths not stored; approximate with explicit + others share
oth=np.mean([sum(p for c,p in r['mcrs'].items() if ':' not in c) for r in R])
print(f"模型「其他」比分平均占 {oth:.1%}")
# total goals distribution
SPDB=f"{SP}/t110pack/t110-input/zucai.db"
c=sqlite3.connect(f"file:{SPDB}?mode=ro&immutable=1",uri=True)
dist_a=collections.Counter(min(r['ft'][0]+r['ft'][1],5) for r in R)
dist_m=collections.Counter()
for r in R:
    for cc,p in r['mcrs'].items():
        if ':' in cc:
            h,a=map(int,cc.split(':')); dist_m[min(h+a,5)]+=p
        else: dist_m[5]+=p  # others are mostly high scoring
dist_k=collections.Counter()
for r in R:
    for cc,p in r['kcrs'].items():
        if ':' in cc:
            h,a=map(int,cc.split(':')); dist_k[min(h+a,5)]+=p
        else: dist_k[5]+=p
print("总进球分布（0/1/2/3/4/5+）：")
for g in range(6):
    print(f"  {g}{'+' if g==5 else ''} 球: 模型 {dist_m[g]/n:5.1%}  竞彩 {dist_k[g]/n:5.1%}  实际 {dist_a[g]/n:5.1%}")
