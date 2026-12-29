"""把参考程序放到真库上跑：读多久、拼得通多少场、每个月初拟合多久、分数对不对得上原型。只读，断网。"""
import sys,time,resource
from pathlib import Path
t0=time.time()
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
from zucai.predict.base import utc
rss=lambda:round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
db=Path(sys.argv[1]); months=sys.argv[2].split(',')
corpus=load_corpus(db,with_absences=False); print('corpus',round(time.time()-t0),'秒',rss(),'MB',flush=True)
t=time.time(); players=PlayerHistory.read(db,with_absences=False,full_metrics=True); print('players',round(time.time()-t),'秒',rss(),'MB',flush=True)
pitch=PitchHistory(corpus,players)
for m in months:
    at=utc(m+'-01T00:00:00Z'); t=time.time(); rows=corpus.view(at,with_schedule=False,extended_technical=True,metric_profile=FULL_METRIC_PROFILE); a=time.time()-t
    t=time.time(); rows=players.snapshot_rows(rows,at); b=time.time()-t
    t=time.time(); s=pitch.scores(at,rows); c=time.time()-t
    print(m,'行',len(rows),'view',round(a,1),'挑',round(b,1),'分数',round(c,1),'秒',s.receipt,rss(),'MB',flush=True)
