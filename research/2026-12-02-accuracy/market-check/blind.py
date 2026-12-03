"""Model vs market vs a 'closed-eyes' baseline (same historical frequencies for every match)."""
import pickle, sqlite3, collections, math
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
c=sqlite3.connect(f"file:{SP}/t110pack/t110-input/zucai.db?mode=ro&immutable=1",uri=True)
EXPL={'h':['1:0','2:0','2:1','3:0','3:1','3:2','4:0','4:1','4:2','5:0','5:1','5:2'],'d':['0:0','1:1','2:2','3:3'],'a':['0:1','0:2','1:2','0:3','1:3','2:3','0:4','1:4','2:4','0:5','1:5','2:5']}
OTHER={'h':'5+','d':'draw_other','a':'away_other'}
def res(h,a): return 'h' if h>a else ('d' if h==a else 'a')
def crs_cat(h,a):
    s=f"{h}:{a}"; r=res(h,a); return s if s in EXPL[r] else OTHER[r]
def tg(n): return str(min(n,5))
hist=c.execute("""select r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals from matches m join results r on r.match_id=m.match_id
  where m.source='fd' and m.kickoff_utc between '2023-07-01' and '2026-07-01'""").fetchall()
def freq(items, cats):
    cnt=collections.Counter(items); n=sum(cnt.values())
    return {k:(cnt[k]+1)/(n+len(cats)) for k in cats}
cats_crs=sum(EXPL.values(),[])+list(OTHER.values())
base={'1x2':freq([res(h,a) for h,a,_,_ in hist],['h','d','a']),
      'crs':freq([crs_cat(h,a) for h,a,_,_ in hist],cats_crs),
      'hafu':freq([res(x,y)+res(h,a) for h,a,x,y in hist if x is not None],[i+j for i in 'hda' for j in 'hda']),
      'ttg':freq([tg(h+a) for h,a,_,_ in hist],[str(i) for i in range(6)])}
print("历史样本", len(hist), "场；常见比分:", sorted(base['crs'].items(), key=lambda kv:-kv[1])[:4], " 胜平负:", {k:round(v,3) for k,v in base['1x2'].items()})
# ttg market + model per record
for r in recs:
    g=r['gen'][:26]+'Z' if not r['gen'].endswith('Z') else r['gen']
    s=c.execute("select max(snapshot_utc) from odds where match_id=? and pool='ttg' and snapshot_utc<=?",(r['match_id'],g)).fetchone()[0]
    r['kttg']=None
    if s:
        od={sel:p for sel,p in c.execute("select selection,price from odds where match_id=? and pool='ttg' and snapshot_utc=?",(r['match_id'],s))}
        z=sum(1/p for p in od.values()); d=collections.Counter()
        for k,p in od.items(): d[str(min(int(k.rstrip('+')),5))]+=(1/p)/z
        r['kttg']=dict(d)
    d=collections.Counter()
    for k,p in r['mcrs'].items():
        d[tg(sum(map(int,k.split(':')))) if ':' in k else '5']+=p
    r['mttg']=dict(d); r['actual_ttg']=tg(r['ft'][0]+r['ft'][1])
def ll(p): return -math.log(max(p,1e-9))
def show(name, R, mk, kk, ak, bk):
    n=len(R)
    lm=np.mean([ll(r[mk].get(r[ak],0)) for r in R]); lk=np.mean([ll(r[kk].get(r[ak],0)) for r in R]); lb=np.mean([ll(base[bk][r[ak]]) for r in R])
    top=lambda d:max(d,key=d.get)
    hm=sum(top(r[mk])==r[ak] for r in R); hk=sum(top(r[kk])==r[ak] for r in R); hb=sum(top(base[bk])==r[ak] for r in R)
    prog=(lb-lm)/(lb-lk) if lb!=lk else float('nan')
    print(f"{name}（{n} 场）：首选猜中 闭眼 {hb}（每场都猜 {top(base[bk])}） / 模型 {hm} / 赔率 {hk}；"
          f"实际结果事先给的把握(几何平均) 闭眼 {math.exp(-lb):.3f} 模型 {math.exp(-lm):.3f} 赔率 {math.exp(-lk):.3f}；从闭眼到赔率，模型走了 {prog:.0%}")
show("胜平负",[r for r in recs if r['k1x2']],'m1x2','k1x2','actual_1x2','1x2')
show("比分",[r for r in recs if r['kcrs']],'mcrs','kcrs','actual_crs','crs')
show("半全场",[r for r in recs if r['khafu'] and r['mhafu']],'mhafu','khafu','actual_hafu','hafu')
show("总进球(0/1/2/3/4/5+)",[r for r in recs if r['kttg']],'mttg','kttg','actual_ttg','ttg')

rng=np.random.default_rng(3301)
def ci(name,R,mk,ak,bk,kk):
    d=np.array([ll(r[mk].get(r[ak],0))-ll(base[bk][r[ak]]) for r in R])
    e=np.array([ll(r[kk].get(r[ak],0))-ll(base[bk][r[ak]]) for r in R])
    n=len(d); bs=[d[rng.integers(0,n,n)].mean() for _ in range(2000)]; be=[e[rng.integers(0,n,n)].mean() for _ in range(2000)]
    print(f"{name}: 模型比闭眼 {d.mean():+.3f} [{np.percentile(bs,2.5):+.3f},{np.percentile(bs,97.5):+.3f}]  赔率比闭眼 {e.mean():+.3f} [{np.percentile(be,2.5):+.3f},{np.percentile(be,97.5):+.3f}]（负数=比闭眼好）")
ci("胜平负",[r for r in recs if r['k1x2']],'m1x2','actual_1x2','1x2','k1x2')
ci("比分",[r for r in recs if r['kcrs']],'mcrs','actual_crs','crs','kcrs')
ci("半全场",[r for r in recs if r['khafu'] and r['mhafu']],'mhafu','actual_hafu','hafu','khafu')
ci("总进球",[r for r in recs if r['kttg']],'mttg','actual_ttg','ttg','kttg')
R=[r for r in recs if r['kttg']]
for k in [str(i) for i in range(6)]:
    print(f" 总进球 {k}{'+' if k=='5' else ''}: 闭眼 {base['ttg'][k]:.1%} 模型 {np.mean([r['mttg'].get(k,0) for r in R]):.1%} 赔率 {np.mean([r['kttg'].get(k,0) for r in R]):.1%} 实际 {np.mean([r['actual_ttg']==k for r in R]):.1%}")
