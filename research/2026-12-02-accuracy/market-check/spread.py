import json, sqlite3, subprocess, pickle, collections
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
c=sqlite3.connect(f"file:{SP}/t110pack/t110-input/zucai.db?mode=ro&immutable=1",uri=True)
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
scored={(json.loads(l)['match_id'],json.loads(l)['generated_utc']):json.loads(l) for l in open(f"{SP}/scored.jsonl")}
cache={}
out=[]
for r in recs:
    s=scored[(r['match_id'],r['gen'])]; p=s['forecast_path']
    if p not in cache: cache[p]=json.loads(subprocess.run(["git","-C","/home/user/FOOTBALL","show",f"FETCH_HEAD:{p}"],capture_output=True).stdout)
    f=[x for x in cache[p]['predictions'] if x['match_id']==r['match_id']][0]
    M=np.array(f['score_matrix']); M=M/M.sum(); i,j=np.indices(M.shape); mt=float((M*(i+j)).sum())
    g=r['gen'][:26]+'Z' if not r['gen'].endswith('Z') else r['gen']
    snap=c.execute("select max(snapshot_utc) from odds where match_id=? and pool='ttg' and snapshot_utc<=?",(r['match_id'],g)).fetchone()[0]
    if not snap: continue
    od={sel:pr for sel,pr in c.execute("select selection,price from odds where match_id=? and pool='ttg' and snapshot_utc=?",(r['match_id'],snap))}
    z=sum(1/x for x in od.values()); kt=sum((7.6 if k=='7+' else int(k))*(1/x)/z for k,x in od.items())
    out.append((mt,kt,r['ft'][0]+r['ft'][1]))
a=np.array(out); print("场数",len(a),"平均：模型",a[:,0].mean().round(2),"赔率",a[:,1].mean().round(2),"实际",a[:,2].mean().round(2))
print("各场预期进球的分散程度（标准差）：模型",a[:,0].std().round(2),"赔率",a[:,1].std().round(2))
print("与实际进球的相关：模型",np.corrcoef(a[:,0],a[:,2])[0,1].round(3),"赔率",np.corrcoef(a[:,1],a[:,2])[0,1].round(3))
for name,col in (("模型",0),("赔率",1)):
    q=np.quantile(a[:,col],[1/3,2/3])
    for lo,hi,lab in ((-1,q[0],"预期最少的三分之一"),(q[0],q[1],"中间三分之一"),(q[1],99,"预期最多的三分之一")):
        m=(a[:,col]>lo)&(a[:,col]<=hi)
        print(f" 按{name}分：{lab} {m.sum()} 场，{name}预期 {a[m,col].mean():.2f}，实际 {a[m,2].mean():.2f}")
