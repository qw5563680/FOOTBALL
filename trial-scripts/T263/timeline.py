"""用首发、换人、红牌、进球把每场拼成一段一段，数一数能拼通的有多少（只读）。
用法：python3 -I timeline.py <zucai.db> <出口.json>"""
import sqlite3,sys,time,json,collections
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True); t0=time.time()
C=collections.Counter
cols=[r[1] for r in db.execute('pragma table_info(match_events)')]; print(cols)
# 每个接口编号只留最新一版
def latest(sql):
    out={}
    for fx,side,key,ver,*rest in db.execute(sql):
        k=(fx,side,key); 
        if k not in out or out[k][0]<ver: out[k]=(ver,rest)
    return out
L=collections.defaultdict(lambda:{'home':{'start':{},'bench':{}},'away':{'start':{},'bench':{}}})
for (fx,side,key),(v,(role,pid)) in latest("select provider_fixture_id,side,record_key,version,role,player_id from match_lineups where role in ('start','bench') and player_id is not null and provider='apif'").items():
    if side in ('home','away'): L[fx][side][role][pid]=1
print('名单',len(L),round(time.time()-t0))
E=collections.defaultdict(list)
for (fx,side,key),(v,(typ,det,el,ex,p,a)) in latest("select provider_fixture_id,side,record_key,version,event_type,detail,elapsed,extra,player_id,assist_id from match_events where provider='apif'").items():
    E[fx].append((el,ex or 0,side,typ,det,p,a))
print('事件',len(E),round(time.time()-t0))
S=C(); who=C(); neg=C(); bad=C()
for fx,l in L.items():
    if fx not in E: S['没有事件']+=1; continue
    if any(len(l[s]['start'])!=11 for s in l): S['首发不是十一个']+=1; continue
    on={s:set(l[s]['start']) for s in l}; bench={s:set(l[s]['bench']) for s in l}; used={s:set() for s in l}
    ok=True; why=None
    for el,ex,side,typ,det,p,a in sorted((e for e in E[fx] if e[0] is not None),key=lambda e:(e[0],e[1])):
        if typ=='subst':
            if side not in on: ok=False; why='换人没写哪一队'; continue
            po,ao=p in on[side],a in on[side]
            pb,ab=p in bench[side],a in bench[side]
            k=('p在场' if po else 'p替补' if pb else 'p没有' if p is None else 'p别的')+'|'+('a在场' if ao else 'a替补' if ab else 'a没有' if a is None else 'a别的'); who[k]+=1
            if po and not ao and a is not None: on[side].discard(p); on[side].add(a)
            elif ao and not po and p is not None: on[side].discard(a); on[side].add(p)
            else: ok=False; why=why or k
        elif typ=='Card' and det and ('Red' in det or 'Second' in det):
            if p in on.get(side,()): on[side].discard(p)
            elif p is None: S['红牌没编号']+=1
    S['拼得通' if ok else '拼不通']+=1
    if why: bad[why]+=1
print(dict(S)); print('换人两个人各在哪',who.most_common(12)); print('拼不通的原因',bad.most_common(10))
json.dump(dict(S=S,who=who,bad=bad),open(sys.argv[2],'w'),ensure_ascii=False)
print(round(time.time()-t0))
