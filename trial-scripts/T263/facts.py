"""进球、换人、红黄牌、VAR、阵型、站位、替补席：写单要用的几样数（只读）。用法：python3 -I facts.py <zucai.db>"""
import sqlite3,sys,time,json,collections
C=collections.Counter
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True); t0=time.time()
def latest(sql):
    out={}
    for fx,side,key,ver,*rest in db.execute(sql):
        k=(fx,side,key)
        if k not in out or out[k][0]<ver: out[k]=(ver,rest)
    return out
ev=latest("select provider_fixture_id,side,record_key,version,event_type,detail,elapsed,extra,player_id,assist_id,match_id from match_events where provider='apif'")
det=C(); 
for v in ev.values(): det[(v[1][0],v[1][1])]+=1
for k,n in det.most_common(40): print('  ',k,n)
# 进球条数和九十分钟比分
res={r[0]:r[1:] for r in db.execute("select match_id,home_goals,away_goals from results")}
lg={r[0]:(r[1],r[2]) for r in db.execute("select match_id,league,kickoff_utc from matches")}
g=collections.defaultdict(lambda:[0,0]); fx_match={}; late=C()
for (fx,side,key),(ver,(typ,d,el,ex,p,a,mid)) in ev.items():
    fx_match[fx]=mid
    if typ=='Goal' and (d or '')!='Missed Penalty':
        if el is not None and el>90: late['九十分钟以后的球']+=1; continue
        if side in('home','away'): g[fx][side=='away']+=1
        else: late['没写哪一队']+=1
same=C()
for fx,mid in fx_match.items():
    if mid in res: same[tuple(g[fx])==tuple(res[mid])]+=1
print('进球条数和库里九十分钟比分一样',dict(same),dict(late))
subs=C()
for v in ev.values():
    typ,d,el,ex,*_=v[1]
    if typ=='subst' and el is not None: subs[min(el//5*5,95)]+=1
print('换人在第几分钟',sorted(subs.items()))
half=sum(1 for v in ev.values() if v[1][0]=='subst' and v[1][2] is not None and v[1][2]<=45); print('上半场就换下',half,'占',round(half/sum(subs.values()),4))
# VAR 按赛事季
var=C(); al=C()
for (fx,side,key),(ver,x) in ev.items():
    if x[0]=='Var': var[(lg.get(x[6],('?','?'))[0])]+=1
for fx,mid in fx_match.items(): al[lg.get(mid,('?','?'))[0]]+=1
print('VAR 条数最多的',[(k,n,al[k]) for k,n in var.most_common(25)]); print('一条 VAR 都没有的赛事',[(k,n) for k,n in al.most_common() if not var[k]][:25])
print(round(time.time()-t0))
