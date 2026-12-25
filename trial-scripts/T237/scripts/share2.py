"""在用的对照：接口和别的来源都有比赛的，按队按季数——别的来源的比赛里有几成能和接口的比赛配成对。只列配得少的。只读。"""
import sqlite3,sys,json,collections
from datetime import datetime
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1",uri=True); al=json.load(open(sys.argv[2]))
ts=lambda k: datetime.fromisoformat(k.replace("Z","+00:00")).timestamp()
team={}; 
for i,n,a in db.execute("select id,name,aliases from teams"):
    for x in json.loads(a or "[]"):
        if x.startswith("apif:") and ":team:" in x: team[x]=(i,n)
link=collections.defaultdict(set)
for p,c in db.execute("select provider_match_id,counterpart_id from result_source_links"): link[p].add(c); link[c].add(p)
for m,c in db.execute("select match_id,counterpart_id from matches where counterpart_id is not null"): link[m].add(c); link[c].add(m)
direct={m for m,c in db.execute("select match_id,counterpart_id from matches where counterpart_id like 'apif:%'")}|{m for m, in db.execute("select match_id from apif_fixture_index where match_id not like 'apif:%'")}|{k for k,v in link.items() if any(x.startswith("apif:") for x in v)}
by=collections.defaultdict(lambda: ([],[])); names=dict(db.execute("select id,name from teams"))
for m,s,l,h,a,k,st in db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches where status='finished'"):
    for t in (h,a): by[l,t][0 if s=="apif" else 1].append((ts(k),m,h,a,k))
tot=collections.Counter(); low=[]
for l,es in al.items():
    for pid,e in es.items():
        if not isinstance(e,dict) or e.get("status") not in("approved","auto_verified"): continue
        g=team.get(f"apif:{l}:team:{pid}"); 
        if not g: continue
        A,O=by[l,g[0]]
        if not O: continue
        seas=lambda k:(int(k[:4])-(int(k[5:7])<7))
        a=collections.defaultdict(list); 
        for x in A: a[seas(x[4])].append(x)
        o=collections.defaultdict(list)
        for x in O: o[seas(x[4])].append(x)
        for s in sorted(o):
            if not a[s] and not any(x[1] in direct for x in o[s]): tot["接口这一季没有比赛的队季"]+=1; continue
            ok=sum(x[1] in direct or any((abs(x[0]-y[0])<=3*3600 and x[2:4]==y[2:4]) or y[1] in link[x[1]] for y in a[s]) for x in o[s])
            near=sum(x[1] in direct or any(abs(x[0]-y[0])<=36*3600 and x[2:4]==y[2:4] for y in a[s]) for x in o[s])
            tot["队季"]+=1; tot["别的来源的场"]+=len(o[s]); tot["配成对"]+=ok; tot["配成对（36小时内）"]+=near
            if near*2<len(o[s]) and len(o[s])>=3 and (len(a[s])>=3): low.append((l,pid,g[1],s,"别的来源",len(o[s]),"接口",len(a[s]),"配成对",ok,near,o[s][0][1],o[s][0][4][:10],(a[s] or [("","","","","")])[0][1]))
print(dict(tot)); print("两边都不少于 3 场、配成对不到一半的队季",len(low)); [print(x) for x in low[:25]]
