"""Collect model vs jc-market probabilities for 1X2, correct score, HT/FT on scored matches (read-only)."""
import json, sqlite3, subprocess, collections, pickle
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
DB=f"{SP}/t110pack/t110-input/zucai.db"
c=sqlite3.connect(f"file:{DB}?mode=ro&immutable=1",uri=True)
rows=[json.loads(l) for l in open(f"{SP}/scored.jsonl")]
by={}
for r in rows:
    if r['model_name']!='dixon-coles': continue
    k=r['match_id']
    if k not in by or r['generated_utc']>by[k]['generated_utc']: by[k]=r
batches={}
def batch(path):
    if path not in batches:
        out=subprocess.run(["git","-C","/home/user/FOOTBALL","show",f"FETCH_HEAD:{path}"],capture_output=True)
        batches[path]=json.loads(out.stdout) if out.returncode==0 else None
    return batches[path]
EXPL={'h':['1:0','2:0','2:1','3:0','3:1','3:2','4:0','4:1','4:2','5:0','5:1','5:2'],
      'd':['0:0','1:1','2:2','3:3'],
      'a':['0:1','0:2','1:2','0:3','1:3','2:3','0:4','1:4','2:4','0:5','1:5','2:5']}
OTHER={'h':'5+','d':'draw_other','a':'away_other'}
def crs_cat(h,a):
    s=f"{h}:{a}"; res='h' if h>a else ('d' if h==a else 'a')
    return s if s in EXPL[res] else OTHER[res]
recs=[]
miss=collections.Counter()
for mid,r in by.items():
    b=batch(r['forecast_path'])
    if b is None: miss['batch']+=1; continue
    fr=[p for p in b['predictions'] if p['match_id']==mid]
    if not fr: miss['row']+=1; continue
    fr=fr[0]
    ht=c.execute("select ht_home_goals,ht_away_goals,home_goals,away_goals from results where match_id=?",(mid,)).fetchone()
    if not ht or ht[0] is None: miss['ht']+=1; continue
    if (ht[2],ht[3])!=(r['home_goals'],r['away_goals']): miss['ft_mismatch']+=1
    M=fr.get('score_matrix'); hf=(fr.get('half_full_time') or {}).get('probabilities')
    # model score categories
    tot=sum(sum(x) for x in M)
    mcat=collections.Counter()
    for i,row in enumerate(M):
        for j,p in enumerate(row): mcat[crs_cat(i,j)]+=p/tot
    # market snapshots <= generated time
    gen=r['generated_utc'].replace('+00:00','Z')
    def snap(pool):
        s=c.execute("select max(snapshot_utc) from odds where match_id=? and pool=? and snapshot_utc<=?",(mid,pool,r['generated_utc'][:26]+'Z' if 'Z' not in r['generated_utc'] else r['generated_utc'])).fetchone()[0]
        if not s: return None,None
        od={sel:price for sel,price in c.execute("select selection,price from odds where match_id=? and pool=? and snapshot_utc=?",(mid,pool,s))}
        z=sum(1/p for p in od.values()); return s,{k:(1/v)/z for k,v in od.items()}
    cs,cm=snap('crs'); hs,hm=snap('hafu')
    hres='h' if ht[0]>ht[1] else ('d' if ht[0]==ht[1] else 'a')
    fres='h' if ht[2]>ht[3] else ('d' if ht[2]==ht[3] else 'a')
    recs.append(dict(match_id=mid, league=r['league'], kickoff=r['kickoff_utc'], gen=r['generated_utc'],
        ft=(ht[2],ht[3]), htg=(ht[0],ht[1]), actual_1x2=r['actual'], actual_crs=crs_cat(ht[2],ht[3]), actual_hafu=hres+fres,
        m1x2=r['model']['probabilities'], k1x2=(r.get('market') or {}).get('probabilities'),
        mcrs=dict(mcat), kcrs=cm, crs_snap=cs, mhafu=hf, khafu=hm, hafu_snap=hs,
        raw_top=[t['score'] for t in fr.get('top_scores',[])], raw_actual_p=(M[ht[2]][ht[3]]/tot if ht[2]<len(M) and ht[3]<len(M[0]) else 0.0),
        hf_status=(fr.get('half_full_time') or {}).get('status')))
print("records",len(recs),"missing",dict(miss))
pickle.dump(recs,open(f"{SP}/mkt/recs.pkl","wb"))
# sanity: matrix orientation vs top_scores
x=recs[0]; print(x['match_id'], x['raw_top'][:3], sorted(x['mcrs'].items(), key=lambda kv:-kv[1])[:3])
print("with crs odds:",sum(1 for r in recs if r['kcrs']),"with hafu odds:",sum(1 for r in recs if r['khafu']),"with model hafu:",sum(1 for r in recs if r['mhafu']))
print(collections.Counter(r['hf_status'] for r in recs))
