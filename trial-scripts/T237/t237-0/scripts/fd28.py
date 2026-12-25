"""28 支「英文名一份、接口编号一份」的俱乐部：按赛季把两份排在一起，看是不是每季只在一个联赛、有没有同一天撞车。只读。"""
import sqlite3,sys,collections,datetime as dt
c=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True); N={i:n for i,n in c.execute("select id,name from teams")}; I={n:i for i,n in N.items()}
P={"Cuiaba":("1193",None),"Ajaccio":("98",None),"Caen":("88",None),"Huddersfield":("37",None),"Sheffield Weds":("74","谢周三"),"Boavista":("222",None),"America MG":("125",None),"Atletico GO":("144",None),"Bordeaux":("78",None),"Quevilly Rouen":("431",None),"Valenciennes":("105",None),"Blackpool":("1356","布莱克浦"),"Reading":("53",None),"Rotherham":("73",None),"Plymouth":("1357",None),"Sport Recife":("123",None),"Goias":("151",None),"Nimes":("92",None),"Niort":("113",None),"Barnsley":("747","巴恩斯利"),"Peterboro":("1350",None),"Wigan":("61","维冈"),"Avai":("145",None),"Criciuma":("140",None),"Concarneau":("1300",None),"Martigues":("3200",None),"Kumamoto":("314",None),"Montedio Yamagata":("312","山形山神")}
CAL={"巴甲","巴乙","日职","日乙","巴西杯","日天皇杯","日联赛杯"}
def season(l,k): 
    y,m=int(k[:4]),int(k[5:7]); return y if l in CAL else (y if m>=7 else y-1)
bad=0; tot=0
tw=collections.Counter()
for e,(p,f) in P.items():
    ids={}
    if e in I: ids[I[e]]="英"
    for n,i in I.items():
        if n==f"apif:team:{p}": ids[i]="接"
    if f and f in I: ids[I[f]]="中"
    q=[]
    for i,t in ids.items():
        for m,s,l,h,a,k,st in c.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches where home_team_id=? or away_team_id=?",(i,i)): q.append((k[:19],l,t,m,h==i,st,a if h==i else h))
    q.sort(); tot+=sum(1 for x in q if x[2]=="英")
    S=collections.defaultdict(lambda:collections.defaultdict(collections.Counter))
    for k,l,t,m,h,st,o in q: S[season(l,k)][l][t]+=1
    LEA=lambda l: not any(w in l for w in ("杯","锦标赛","欧冠","欧罗巴","欧协联","友谊"))
    two=[(s,[l for l in v if LEA(l)]) for s,v in S.items() if len([l for l in v if LEA(l)])>1]
    near=[]
    for a,b in zip(q,q[1:]):
        d=(dt.datetime.fromisoformat(b[0])-dt.datetime.fromisoformat(a[0])).total_seconds()/3600
        if d<48 and a[2]!=b[2] and "cancelled" not in (a[5],b[5]): near.append((round(d,1),a[1],a[2],a[3],b[1],b[2],b[3]))
    line=[]
    for s in sorted(S):
        lea=[f"{l}"+"".join(f"{t}{n}" for t,n in S[s][l].items()) for l in S[s] if LEA(l)]; cup=sum(sum(v.values()) for l,v in S[s].items() if not LEA(l)); line.append(f"{s}:{'+'.join(lea) or '—'}"+(f"·杯{cup}" if cup else ""))
    bad+=bool(two); print(f"## {e}／{p}"+(f"／{f}" if f else ""),"份数",len(ids),"｜同季两个联赛",two or "无","｜两份之间隔不到 48 小时",near or "无"); print("   ","  ".join(line))
print("英文名那份队场合计",tot,"同季出现两个联赛的俱乐部",bad)
