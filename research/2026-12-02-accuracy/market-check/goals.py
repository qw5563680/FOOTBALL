import json, sqlite3, subprocess, collections, pickle
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
c=sqlite3.connect(f"file:{SP}/t110pack/t110-input/zucai.db?mode=ro&immutable=1",uri=True)
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
rows={json.loads(l)['match_id']+'|'+json.loads(l)['generated_utc']:json.loads(l) for l in open(f"{SP}/scored.jsonl")}
cache={}
def batch(path):
    if path not in cache:
        cache[path]=json.loads(subprocess.run(["git","-C","/home/user/FOOTBALL","show",f"FETCH_HEAD:{path}"],capture_output=True).stdout)
    return cache[path]
out=[]
for r in recs:
    s=[x for x in rows.values() if x['match_id']==r['match_id'] and x['generated_utc']==r['gen'] and x['model_name']=='dixon-coles'][0]
    fr=[p for p in batch(s['forecast_path'])['predictions'] if p['match_id']==r['match_id']][0]
    ts=fr.get('team_strengths') or {}
    lam=(ts.get('home_expected_goals') or 0)+(ts.get('away_expected_goals') or 0)
    g=r['gen'][:26]+'Z' if not r['gen'].endswith('Z') else r['gen']
    snap=c.execute("select max(snapshot_utc) from odds where match_id=? and pool='ttg' and snapshot_utc<=?",(r['match_id'],g)).fetchone()[0]
    mk=None
    if snap:
        od={sel:p for sel,p in c.execute("select selection,price from odds where match_id=? and pool='ttg' and snapshot_utc=?",(r['match_id'],snap))}
        z=sum(1/p for p in od.values()); mk=sum((7.6 if k=='7+' else int(k))*(1/p)/z for k,p in od.items())
    out.append(dict(league=r['league'],lam=lam if lam>0 else None,mk=mk,act=r['ft'][0]+r['ft'][1]))
L=[o for o in out if o['lam'] and o['mk'] is not None]
print(f"{len(L)} 场：每场平均进球 模型预期 {np.mean([o['lam'] for o in L]):.2f}，竞彩总进球赔率隐含 {np.mean([o['mk'] for o in L]):.2f}，实际 {np.mean([o['act'] for o in L]):.2f}")
by=collections.defaultdict(list)
for o in L: by[o['league']].append(o)
for lg,v in sorted(by.items(), key=lambda kv:-len(kv[1]))[:12]:
    print(f"  {lg:6s} n={len(v):3d} 模型 {np.mean([o['lam'] for o in v]):.2f} 竞彩 {np.mean([o['mk'] for o in v]):.2f} 实际 {np.mean([o['act'] for o in v]):.2f}")
# history: same leagues' average goals per match by season
for lg in ['英超','西甲','意甲','德甲','法甲','荷甲','葡超']:
    q=c.execute("""select substr(m.kickoff_utc,1,7) ym, avg(r.home_goals+r.away_goals), count(*) from matches m join results r on r.match_id=m.match_id
      where m.league=? and m.source='fd' and m.kickoff_utc between '2024-08-01' and '2026-06-30' group by case when m.kickoff_utc<'2025-07-01' then 'a' else 'b' end""",(lg,)).fetchall()
    q2=c.execute("""select avg(r.home_goals+r.away_goals), count(*) from matches m join results r on r.match_id=m.match_id
      where m.league=? and m.kickoff_utc between '2026-08-01' and '2026-12-01'""",(lg,)).fetchone()
    print(f"  历史 {lg}: 2024-25 {q[0][1]:.2f}({q[0][2]}) 2025-26 {q[1][1]:.2f}({q[1][2]}) 本季至今 {q2[0]:.2f}({q2[1]})")
