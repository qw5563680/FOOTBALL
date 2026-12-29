"""把每场拼成一段一段（谁在场、多久、进了几个），存成数组。只读，断网。
用法：python -B build.py <zucai.db> <出口.npz>
只用首发、替补名单、换人、红牌、进球的事件；加时和点球大战（elapsed>90）不算；拼不通的场整场不要。"""
import sqlite3,sys,time,collections
import numpy as np
D=collections.defaultdict; C=collections.Counter
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True); t0=time.time()
def latest(sql):
    out={}
    for fx,side,key,ver,*rest in db.execute(sql):
        k=(fx,side,key)
        if k not in out or out[k][0]<ver: out[k]=(ver,rest)
    return out
match={r[0]:r[1:] for r in db.execute("select match_id,league,home_team_id,away_team_id,kickoff_utc from matches")}
res={r[0]:r[1:] for r in db.execute("select match_id,home_goals,away_goals,ht_home_goals,ht_away_goals from results")}
L=D(lambda:{'home':({},{}),'away':({},{})}); fxm={}
for (fx,side,key),(v,(role,pid,mid)) in latest("select provider_fixture_id,side,record_key,version,role,player_id,match_id from match_lineups where role in ('start','bench') and player_id is not null and provider='apif'").items():
    if side in('home','away'): L[fx][side][role=='bench'][pid]=1; fxm[fx]=mid
E=D(list)
for (fx,side,key),(v,(typ,det,el,ex,p,a)) in latest("select provider_fixture_id,side,record_key,version,event_type,detail,elapsed,extra,player_id,assist_id from match_events where provider='apif'").items():
    if el is not None and 0<=el<=90 and side in('home','away'): E[fx].append((el,ex or 0,{'subst':0,'Card':1,'Goal':2}.get(typ,3),key,side,typ,(det or '').casefold(),p,a))
print('读完',round(time.time()-t0))
pid_ix={}; rows=[]; meta=[]; xi=[]; bench=[]; S=C()
def ix(p): return pid_ix.setdefault(p,len(pid_ix))
order=sorted((match[fxm[fx]][3],fx) for fx in L if fxm.get(fx) in match and fxm[fx] in res)
for ko,fx in order:
    l=L[fx]; mid=fxm[fx]; lg,h,a_,_=match[mid]
    if any(len(l[s][0])!=11 for s in l): S['首发不齐']+=1; continue
    on={s:set(l[s][0]) for s in l}; ok=True; seg=[]; start=0; gd=0; goals={'home':0,'away':0}
    ev=sorted(E.get(fx,()))
    i=0
    while i<len(ev) and ok:
        el=ev[i][0]; j=i
        while j<len(ev) and ev[j][0]==el: j+=1
        g=[e for e in ev[i:j] if e[5]=='Goal' and e[6]!='missed penalty']
        for e in g: goals[e[4]]+=1; gd+=1 if e[4]=='home' else -1     # 同一分钟的球算在换人以前那一段
        ch=[e for e in ev[i:j] if e[5]=='subst' or (e[5]=='Card' and ('red' in e[6] or 'second' in e[6]))]
        if ch:
            seg.append((start,el,gd,frozenset(on['home']),frozenset(on['away']))); start,gd=el,0
            for e in ch:
                s=e[4]; p,q=e[7],e[8]
                if e[5]=='subst':
                    if p in on[s] and q is not None and q not in on[s]: on[s].discard(p); on[s].add(q)
                    elif q in on[s] and p is not None and p not in on[s]: on[s].discard(q); on[s].add(p)
                    else: ok=False
                elif p in on[s]: on[s].discard(p)
        i=j
    if not ok: S['拼不通']+=1; continue
    seg.append((start,90,gd,frozenset(on['home']),frozenset(on['away'])))
    r=res[mid]
    if (goals['home'],goals['away'])!=(r[0],r[1]): S['进球和比分对不上']+=1; continue
    S['用上']+=1; m=len(meta); meta.append((mid,ko,lg,h,a_,r[0],r[1]))
    xi.append([sorted(ix(p) for p in l['home'][0]),sorted(ix(p) for p in l['away'][0])]); bench.append([sorted(ix(p) for p in l['home'][1]),sorted(ix(p) for p in l['away'][1])])
    for s,e,g,x,y in seg:
        if e<=s and g==0: continue
        rows.append((m,max(e-s,1),g,sorted(ix(p) for p in x),sorted(ix(p) for p in y)))
print(dict(S),'段',len(rows),'人',len(pid_ix),round(time.time()-t0))
import pickle; pickle.dump(dict(meta=meta,rows=rows,xi=xi,bench=bench,pid=list(pid_ix)),open(sys.argv[2],'wb'),4); print(round(time.time()-t0))
