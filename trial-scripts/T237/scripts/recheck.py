"""已经在用的队名对照从头核一遍（只读）：同一个赛事里，接口那边的比赛和别的来源（竞彩、football-data、fdorg）的比赛对得上几场、比分一不一样。"""
import sqlite3,sys,json,collections
from datetime import datetime
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1",uri=True); al=json.load(open(sys.argv[2]))
ts=lambda k: datetime.fromisoformat(k.replace("Z","+00:00")).timestamp()
team={}
for i,n,a in db.execute("select id,name,aliases from teams"):
    for x in json.loads(a or "[]"):
        if x.startswith("apif:") and ":team:" in x: team[x]=(i,n)
res={m:(h,a) for m,h,a in db.execute("select match_id,home_goals,away_goals from results")}
rows=collections.defaultdict(list)
for m,s,l,h,a,k in db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc from matches"):
    rows[l].append((ts(k),s,m,h,a))
link=collections.defaultdict(set)
for p,c in db.execute("select provider_match_id,counterpart_id from result_source_links"): link[p].add(c); link[c].add(p)
for m,c in db.execute("select match_id,counterpart_id from matches where counterpart_id is not null"): link[m].add(c); link[c].add(m)
by=collections.defaultdict(lambda: collections.defaultdict(list))
for l,g in rows.items():
    for t,s,m,h,a in g:
        by[l,h]["apif" if s=="apif" else "别的"].append((t,m,h,a)); by[l,a]["apif" if s=="apif" else "别的"].append((t,m,h,a))
out=collections.Counter(); st=collections.defaultdict(collections.Counter); bad=[]
for l,es in al.items():
    for pid,e in es.items():
        if not isinstance(e,dict) or e.get("status") not in("approved","auto_verified"): continue
        b=f"apif:{l}:team:{pid}"; got=team.get(b); s=e["status"]
        if not got: st[s]["库里还没绑上"]+=1; continue
        g=by[l,got[0]]; A,O=g["apif"],g["别的"]; pair=same=diff=0; ex=[]
        for t,m,h,a in O:
            for t2,m2,h2,a2 in A:
                if abs(t-t2)<=3*3600 and (h,a)==(h2,a2) or m2 in link[m]:
                    pair+=1
                    if m in res and m2 in res:
                        if res[m]==res[m2]: same+=1
                        else: diff+=1; ex.append((m,res[m],m2,res[m2]))
        linked=sum(1 for t,m,h,a in O+A if link[m])
        k=("别的来源一场都没有" if not O else "接口一场都没有（都并到别的来源那一行了）" if not A and linked else "接口一场都没有" if not A else "两边都有、一场都对不上" if not pair else "对得上")
        st[s][k]+=1
        if diff: st[s]["对得上、但有比分不一样"]+=1; bad.append((l,pid,got[1],pair,same,diff,ex[:2]))
        if k in("两边都有、一场都对不上",): bad.append((l,pid,got[1],len(A),len(O),"一场都对不上",A[0][1],O[0][1]))
for s,c in st.items(): print(s,sum(v for k,v in c.items() if k!="对得上、但有比分不一样"),dict(c))
print(len(bad)); [print(x) for x in bad[:25]]
