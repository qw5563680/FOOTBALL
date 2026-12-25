"""T237 试并用：给 28 支「football-data 一份、接口一份」的俱乐部加假装批过的条目。只改你给的那棵树里的两份 json，别在正式仓库里跑。
用法：mk28.py <树> <库> <state/audit/apif_identity_matches.csv> [先不装的接口编号，逗号隔开]"""
import collections,copy,csv,json,sqlite3,sys
ROOT,DB,RAW=sys.argv[1:4]; SKIP=set(sys.argv[4].split(",")) if len(sys.argv)>4 else set()
# 英文名那支：接口编号，有中文正式名的写中文名
P={"Cuiaba":1193,"Ajaccio":98,"Caen":88,"Huddersfield":37,"Boavista":222,"America MG":125,"Atletico GO":144,"Bordeaux":78,"Quevilly Rouen":431,"Valenciennes":105,"Reading":53,"Rotherham":73,"Plymouth":1357,"Sport Recife":123,"Goias":151,"Nimes":92,"Niort":113,"Peterboro":1350,"Avai":145,"Criciuma":140,"Concarneau":1300,"Martigues":3200,"Kumamoto":314}
C={"Sheffield Weds":(74,"谢周三"),"Blackpool":(1356,"布莱克浦"),"Barnsley":(747,"巴恩斯利"),"Wigan":(61,"维冈"),"Montedio Yamagata":(312,"山形山神")}
P={**{k:(v,None) for k,v in P.items()},**C}
c=sqlite3.connect(f"file:{DB}?mode=ro",uri=True); I={n:i for i,n in c.execute("select id,name from teams")}; en=collections.defaultdict(collections.Counter)
for r in csv.DictReader(open(RAW,encoding="utf-8")): en[r["home_provider_id"]][r["home"]]+=1; en[r["away_provider_id"]][r["away"]]+=1
fa,ff=ROOT+"/data/team_aliases/api_football.json",ROOT+"/data/team_aliases/football_data_co_uk.json"; A,F=json.load(open(fa)),json.load(open(ff)); tpl=A["日职"]["299"]; na=nf=0
for e,(p,f) in P.items():
    p=str(p)
    if p in SKIP: continue
    t=I.get("apif:team:"+p)
    for l, in c.execute("select league from matches where home_team_id=? or away_team_id=? group by league",(t,t)).fetchall():
        if A.get(l,{}).get(p,{}).get("status") in ("approved","auto_verified"): continue
        x=copy.deepcopy(tpl); x["name"]=en[p].most_common(1)[0][0]; x["canonical"]=f or e; x["binding_scope"]={"leagues":[l],"category":"club/men/senior/first"}; A.setdefault(l,{})[p]=x; na+=1
    for l, in c.execute("select distinct league from matches where source='fd' and (home_team_id=? or away_team_id=?)",(I[e],I[e])).fetchall() if f else ():
        F.setdefault(l,{})[e]={**{k:tpl[k] for k in ("status","approved_by","approved_utc","approval_pr")},"canonical":f,"evidence":tpl["evidence"]}; nf+=1
print("接口条目加了",na,"；英文名条目加了",nf)
for q,d in ((fa,A),(ff,F)): json.dump(d,open(q,"w"),ensure_ascii=False,indent=2)
