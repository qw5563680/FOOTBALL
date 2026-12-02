import pickle, math, collections
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
rng=np.random.default_rng(3301)
def topk(d,k): return [x for x,_ in sorted(d.items(), key=lambda kv:-kv[1])[:k]]
def report(name, rs, mkey, kkey, akey):
    print(f"\n===== {name}: {len(rs)} 场（模型和竞彩都有） =====")
    n=len(rs)
    for k in (1,3,5):
        mh=sum(r[akey] in topk(r[mkey],k) for r in rs); kh=sum(r[akey] in topk(r[kkey],k) for r in rs)
        print(f" 前{k}名命中: 模型 {mh}/{n}={mh/n:.1%}  竞彩 {kh}/{n}={kh/n:.1%}")
    mr=sum(1 for r in rs if r[akey]==topk(r[mkey],1)[0] and r[akey]!=topk(r[kkey],1)[0])
    kr=sum(1 for r in rs if r[akey]!=topk(r[mkey],1)[0] and r[akey]==topk(r[kkey],1)[0])
    same=sum(1 for r in rs if topk(r[mkey],1)[0]==topk(r[kkey],1)[0])
    print(f" 首选相同 {same}/{n}；模型对赔率错 {mr}，赔率对模型错 {kr}")
    exp_m=sum(max(r[mkey].values()) for r in rs); exp_k=sum(max(r[kkey].values()) for r in rs)
    act_m=sum(r[akey]==topk(r[mkey],1)[0] for r in rs); act_k=sum(r[akey]==topk(r[kkey],1)[0] for r in rs)
    print(f" 首选：模型自己预计中 {exp_m:.1f} 场，实际中 {act_m}；竞彩预计 {exp_k:.1f}，实际 {act_k}")
    pm=np.array([max(r[mkey].get(r[akey],0),1e-6) for r in rs]); pk=np.array([max(r[kkey].get(r[akey],0),1e-6) for r in rs])
    print(f" 实际结果得到的概率：模型 平均 {pm.mean():.3f} 几何 {math.exp(np.log(pm).mean()):.3f}；竞彩 平均 {pk.mean():.3f} 几何 {math.exp(np.log(pk).mean()):.3f}")
    d=-np.log(pm)+np.log(pk)
    bs=[d[rng.integers(0,n,n)].mean() for _ in range(2000)]
    print(f" LL 模型 {(-np.log(pm)).mean():.3f} 竞彩 {(-np.log(pk)).mean():.3f} 差 {d.mean():+.3f} [{np.percentile(bs,2.5):+.3f},{np.percentile(bs,97.5):+.3f}]")
    pm_t=collections.Counter(topk(r[mkey],1)[0] for r in rs); pk_t=collections.Counter(topk(r[kkey],1)[0] for r in rs)
    print(" 模型首选分布:", pm_t.most_common(6)); print(" 竞彩首选分布:", pk_t.most_common(6))
    print(" 实际分布:", collections.Counter(r[akey] for r in rs).most_common(8))
    # calibration over all categories
    for who,key in (("模型",mkey),("竞彩",kkey)):
        bins=collections.defaultdict(lambda:[0,0.0,0])
        for r in rs:
            for cat,p in r[key].items():
                b=min(int(p*100)//5*5,50) if p<0.5 else 50
                bins[b][0]+=1; bins[b][1]+=p; bins[b][2]+= (cat==r[akey])
        line=" ".join(f"[{b}-{b+5}%:{v[1]/v[0]*100:.1f}%→{v[2]/v[0]*100:.1f}% n={v[0]}]" for b,v in sorted(bins.items()) if v[0]>=20)
        print(f" 校准({who}，给的概率→实际出现):", line)
R=[r for r in recs if r['k1x2']]
report("胜平负", R, 'm1x2','k1x2','actual_1x2')
R=[r for r in recs if r['kcrs']]
report("比分（竞彩 31 个选项）", R, 'mcrs','kcrs','actual_crs')
R=[r for r in recs if r['khafu'] and r['mhafu']]
report("半全场（9 个选项）", R, 'mhafu','khafu','actual_hafu')
# model-only top5 as shown in digest (raw top_scores)
n=len(recs); h1=sum(f"{r['ft'][0]}:{r['ft'][1]}"==r['raw_top'][0] for r in recs if r['raw_top']); h5=sum(f"{r['ft'][0]}:{r['ft'][1]}" in r['raw_top'] for r in recs if r['raw_top'])
print(f"\n日报「比分前五」（原始比分，不归并其他）：首选中 {h1}/{n}，前五中 {h5}/{n}")
