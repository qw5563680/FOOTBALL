"""并队前后两份库：哪支挪到哪支、别的列有没有变、各表行数。用法：cmp28.py <并前的库> <并后的库>"""
import sqlite3,sys,json,collections
o=lambda p: sqlite3.connect(f"file:{p}?mode=ro",uri=True)
a,b=o(sys.argv[1]),o(sys.argv[2])
def T(c): return {i:(n,tuple(sorted(json.loads(x)))) for i,n,x in c.execute("select id,name,aliases from teams")}
def M(c): return {r[0]:r[1:] for r in c.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,jc_num,status,result_provider,counterpart_id from matches")}
ta,tb,ma,mb=T(a),T(b),M(a),M(b)
print("球队",len(ta),"→",len(tb),"没了",len(ta.keys()-tb.keys()),"新出",len(tb.keys()-ta.keys()),"比赛",len(ma),"→",len(mb))
mv=collections.Counter(); oth=collections.Counter(); link=[]
for k,x in ma.items():
    y=mb.get(k)
    if y is None: oth["没了"]+=1; continue
    for i in (2,3):
        if x[i]!=y[i]: mv[ta[x[i]][0],tb[y[i]][0]]+=1
    if (x[0],x[1],x[4],x[5],x[6],x[7])!=(y[0],y[1],y[4],y[5],y[6],y[7]): oth["别的列变了"]+=1
    if x[8]!=y[8]: link.append((k,x[8],y[8]))
print("挪动的场次（按主客各算）",sum(mv.values()),"组",len(mv)); print("别的变化",dict(oth),"指针变了",len(link),link[:12])
for k,v in sorted(mv.items(),key=lambda z:-z[1]): print("  ",k[0],"→",k[1],v)
for n in ("results","match_rounds","match_shootouts","apif_fixture_index","result_source_links","match_events","match_stats"):
    try: print(n,a.execute(f"select count(*) from {n}").fetchone()[0],b.execute(f"select count(*) from {n}").fetchone()[0],end="；")
    except Exception as e: print(n,e,end="；")
print()
al=[(ta[i][0],sorted(set(tb[i][1])-set(ta[i][1]))) for i in tb if i in ta and ta[i]!=tb[i]]; print("名字或别名变了的球队",len(al)); 
for x in al[:40]: print("  ",x)
