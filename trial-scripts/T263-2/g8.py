"""「走了、来了几个踢满的人」按不同的旧账界限各数一遍：不设界限、只认最近一年、半年里的比赛。只读、断网，只用 2025-08-01 以前的比赛；不看准不准。
用法：python -B g7.py <src> <库（旁边要有转会名单）> <出口.npz>"""
import sys,time,resource
sys.path.insert(0,sys.argv[1])
from pathlib import Path
import numpy as np
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check as H, history, t164_context
from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
db,out=Path(sys.argv[2]),sys.argv[3]; cutoff=utc('2025-07-28T00:00:00Z'); rss=lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024); say=lambda *a: print(*a,flush=True); t0=time.time()
corpus=history.load_corpus(db,with_absences=True); rows=t164_context.full_history(corpus,cutoff,neutral_venues=H.NeutralVenues.read()); say('读库',round(time.time()-t0),'秒',rss(),'MB',len(rows),'场')
players=H.PlayerHistory.read(db,full_metrics=True); moves=players.transfers; lineups=ExpectedLineups(players,rows,cutoff,None,{},{}); say('球员',round(time.time()-t0),'秒',rss(),'MB')
LIMITS=(240,210,150,120); n=len(rows); val={k:np.full((2*n,2),np.nan,np.float32) for k in LIMITS}; ages=np.full((2*n,4),np.nan,np.float32); memo={k:{} for k in LIMITS}; DAY=86400*10**9
def within(limit):
    if limit is None: return lineups.recent
    def recent(team,at):
        return [g for g in lineups.recent(team,at) if at.value-g.kickoff.value<=limit*DAY]
    return recent
view={k:within(k) for k in LIMITS}; t=time.time()
for i,row in enumerate(rows):
    at=row['kickoff_utc']
    for s,side in enumerate(('home','away')):
        team=row[f'{side}_id']; games=lineups.recent(team,at)
        if not games: continue
        old=[(at.value-g.kickoff.value)/DAY for g in games]; ages[2*i+s]=(old[0],old[min(2,len(old)-1)],old[-1],len(old))
        for k in LIMITS:
            g=games if k is None else [x for x,d in zip(games,old) if d<=k]
            if len(g)<3: continue
            v,_=moves.evidence(team,at,g,moves.gone(team,at,g),None,view[k],memo[k])
            if v['left_minutes'] is not None: val[k][2*i+s]=(v['left_minutes'],v['joined_minutes'])
say('数完',round(time.time()-t),'秒',rss(),'MB')
np.savez_compressed(out,match=np.asarray([r['match_id'] for r in rows]),ages=ages,**{f'v{k or 0}':v for k,v in val.items()})
for k in LIMITS:
    v=val[k]; m=np.isfinite(v[:,0]); say(k,'有数',int(m.sum()),'平均走',v[m,0].mean().round(3),'来',v[m,1].mean().round(3))
say('完',round(time.time()-t0),'秒')
