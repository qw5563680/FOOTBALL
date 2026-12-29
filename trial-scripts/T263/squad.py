"""主力（近五场首发过三场以上）上一场在哪，这一场还首发没有（只读，只看名单，不看比分）。用法：python3 -I squad.py <zucai.db>"""
import sqlite3,sys,time,collections
C=collections.Counter; D=collections.defaultdict
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True); t0=time.time()
rows={}
for fx,side,key,ver,role,pid,tid in db.execute("select provider_fixture_id,side,record_key,version,role,player_id,provider_team_id from match_lineups where role in ('start','bench') and player_id is not null and provider='apif'"):
    k=(fx,side,pid)
    if k not in rows or rows[k][0]<ver: rows[k]=(ver,role,tid)
ko={fx:(k,l) for fx,k,l in db.execute("select distinct l.provider_fixture_id,m.kickoff_utc,m.league from match_lineups l join matches m on m.match_id=l.match_id where l.role='team'")}
G=D(lambda:({},{})); team={}
for (fx,side,pid),(v,role,tid) in rows.items():
    G[(fx,side)][role=='bench'][pid]=1; team[(fx,side)]=tid
seq=D(list)
for k,(s,b) in G.items():
    if len(s)==11 and k[0] in ko: seq[team[k]].append((ko[k[0]][0],k))
n=D(C); streak=D(C); gap=D(C)
for t,l in seq.items():
    l.sort()
    for i in range(5,len(l)):
        last=[G[l[j][1]] for j in range(i-5,i)]; now=G[l[i][1]]
        cnt=C(p for s,_ in last for p in s)
        for p,c in cnt.items():
            if c<3: continue
            s,b=last[-1]
            st='首发' if p in s else '替补席' if p in b else '名单里没有'
            n[st][p in now[0]]+=1
            if st=='名单里没有':
                k=0
                for s2,b2 in reversed(last):
                    if p in s2 or p in b2: break
                    k+=1
                streak[k][p in now[0]]+=1
for name,d in (('上一场在哪',n),('连着几场不在名单',streak)):
    for k,c in sorted(d.items(),key=str): print(name,k,'人次',sum(c.values()),'这一场首发',round(c[True]/sum(c.values()),3))
print('队次',sum(max(0,len(l)-5) for l in seq.values()),round(time.time()-t0))
