"""同一个库，大考用的早截点和今天的截点各读一遍：早截点以前踢完的联赛老比赛，各联赛读得到几场、带射门统计的几场。只数，不看准不准。
count.py <src> <库> <早截点> <晚截点>"""
import sys,time,collections
sys.path.insert(0,sys.argv[1])
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check as H, history, t164_context
early,late=utc(sys.argv[3]),utc(sys.argv[4]); t0=time.time(); corpus=history.load_corpus(Path(sys.argv[2]))
out={}
for name,cut in (('早',early),('晚',late)):
    rows=t164_context.full_history(corpus,cut,neutral_venues=H.NeutralVenues.read()); n=collections.Counter(); k=collections.Counter()
    for r in rows:
        if r['kickoff_utc']<early: n[r['league']]+=1; k[r['league']]+=r.get('technical_available_utc') is not None
    out[name]=(n,k); print(name,cut,len(rows),'场',round(time.time()-t0),'秒',flush=True)
a,b=out['早'],out['晚']; d=sorted(b[0],key=lambda x:-((b[0][x]-a[0][x])+(b[1][x]-a[1][x])))
print('联赛｜读得到的比赛 早/晚｜带统计的 早/晚')
for x in d[:40]:
    if b[0][x]!=a[0][x] or b[1][x]!=a[1][x]: print(x,a[0][x],'/',b[0][x],'｜',a[1][x],'/',b[1][x])
print('合计',sum(a[0].values()),'/',sum(b[0].values()),'｜',sum(a[1].values()),'/',sum(b[1].values()))
