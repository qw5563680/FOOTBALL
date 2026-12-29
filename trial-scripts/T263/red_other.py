"""被罚下的人，下一场别的赛事首发几成；同一赛事隔两场首发几成。只看 2025-08-01 以前。"""
import sys,pickle,collections,datetime as dt,sqlite3
d=pickle.load(open(sys.argv[2],'rb')); day=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()/86400
meta=d['meta']; ko=[day(m[1]) for m in meta]; STOP=day('2025-08-01T00:00:00+00:00'); ids={p:i for i,p in enumerate(d['pid'])}
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True); red=collections.defaultdict(dict)
for m,p,det in db.execute("select match_id,player_id,lower(detail) from match_events where provider='apif' and event_type='Card' and player_id is not null and (lower(detail) like '%red%' or lower(detail) like '%second yellow%')"):
    if p in ids: red[m][ids[p]]='两黄' if 'second' in det or 'yellow' in det else '直红'
T=collections.defaultdict(list)
for k,m in enumerate(meta):
    if ko[k]<STOP: T[m[3]].append((k,0)); T[m[4]].append((k,1))
out=collections.defaultdict(lambda:[0,0]); base=collections.defaultdict(lambda:[0,0])
nat={'国际友谊赛','世预赛','欧国联','欧锦赛','世界杯','美洲杯','非洲杯','亚洲杯'}
for t,g in T.items():
    for n,(k,s) in enumerate(g):
        if meta[k][2] in nat: continue
        off={p:v for p,v in red[meta[k][0]].items() if p in d['xi'][k][s]}
        if not off: continue
        same=0; other=0
        for kk,ss in g[n+1:n+8]:
            if ko[kk]-ko[k]>60 or meta[kk][2] in nat: break
            cur=set(d['xi'][kk][ss])
            if meta[kk][2]==meta[k][2]:
                same+=1
                for p,v in off.items(): out['同赛事第%d场'%same,v][0]+=p in cur; out['同赛事第%d场'%same,v][1]+=1
            elif same==0 and other==0:
                other=1
                for p,v in off.items(): out['先碰上别的赛事',v][0]+=p in cur; out['先碰上别的赛事',v][1]+=1
                for p in set(d['xi'][k][s])-set(off): base['没罚下的，先碰上别的赛事'][0]+=p in cur; base['没罚下的，先碰上别的赛事'][1]+=1
for k,v in sorted(out.items()): print(k,v[1],round(v[0]/v[1],3))
for k,v in base.items(): print(k,v[1],round(v[0]/v[1],3))
