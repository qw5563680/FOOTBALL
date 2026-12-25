"""接口自己给同一支队编两个号：同一个国家（赛事定国家）、英文名归一以后一样、编号不同。只读。"""
import collections,csv,json,re,sqlite3,sys,pathlib,unicodedata
root=pathlib.Path(sys.argv[2]); lib=pathlib.Path(sys.argv[1]); db=sqlite3.connect(f"file:{lib.resolve()}?mode=ro",uri=True)
names=collections.defaultdict(set); where=collections.defaultdict(set)
for r in csv.DictReader((lib.parent/"state/audit/apif_unmatched_teams.csv").open(encoding="utf-8")): names[r["team_id"]].add(r["english_name"]); where[r["team_id"]].add(r["league"])
for l,t in json.loads((root/"data/team_aliases/api_football.json").read_bytes()).items():
    for k,v in t.items(): names[k].add(v.get("name") or ""); where[k].add(l)
for l,h,a,e in db.execute("select league,home_provider_id,away_provider_id,evidence from apif_fixture_index"):
    f=json.loads(e).get("fixture",{}).get("teams",{})
    for i,s in ((h,"home"),(a,"away")):
        if f.get(s): names[str(i)].add(f[s]["name"]); where[str(i)].add(l)
print("有英文名的编号",len(names))
C={"英":["英超","英冠","英甲","英足总杯","英联赛杯","英锦标赛","英社区盾"],"德":["德甲","德乙","德丙","德国杯"],"法":["法甲","法乙","法国杯","法超杯"],"西":["西甲","西国王杯","西超杯"],"意":["意甲","意大利杯","意超杯"],"荷":["荷甲","荷乙","荷兰杯"],"葡":["葡超","葡甲","葡萄牙杯"],"日":["日职","日乙","日天皇杯","日联赛杯"],"韩":["韩职","韩职K2","韩国杯"],"挪":["挪超","挪甲","挪威杯"],"瑞典":["瑞超","瑞典超甲","瑞典杯"],"巴西":["巴甲","巴西杯"],"中":["中超"],"俄":["俄超"],"丹":["丹超"],"芬":["芬超"],"澳":["澳超"],"美":["美职"],"沙":["沙职"]}
land={l:c for c,x in C.items() for l in x}
def norm(n):
    n=unicodedata.normalize("NFKD",n).encode("ascii","ignore").decode().lower().replace("ø","o"); n=re.sub(r"[^a-z0-9 ]"," ",n)
    w=[x for x in n.split() if x not in {"fc","cf","sc","ac","afc","cd","sv","vv","fk","if","ff","bk","ud","club","de","the","as","ssc","us","sk","ik","il","1","rc","sd","ca","ec"}]; return "".join(sorted(w)) if len(w)>1 else "".join(w)
span=collections.defaultdict(lambda:collections.defaultdict(list))
tid={}
for i,n,al in db.execute("select id,name,aliases from teams"):
    if m:=re.fullmatch(r"apif:team:(\d+)",n): tid.setdefault(m[1],set()).add(i)
    for x in json.loads(al or "[]"):
        if m:=re.fullmatch(r"apif:.+:team:(\d+)",x): tid.setdefault(m[1],set()).add(i)
back=collections.defaultdict(set)
for p,s in tid.items():
    for i in s: back[i].add(p)
print("一支正式球队绑了两个以上接口编号的：",[(db.execute("select name from teams where id=?",(i,)).fetchone()[0],sorted(p)) for i,p in back.items() if len(p)>1][:40])
for m,l,k,h,a in db.execute("select match_id,league,kickoff_utc,home_team_id,away_team_id from matches"):
    for t in (h,a):
        for p in back.get(t,()): span[p][l].append(k[:10])
G=collections.defaultdict(set)
for i,ns in names.items():
    for n in ns:
        key=norm(n)
        for c in {land[l] for l in where[i] if l in land}: G[(c,key)].add(i)
out=[(c,k,v) for (c,k),v in G.items() if len(v)>1 and k]
print("同一国家、归一以后同名、编号不同的：",len(out),"组")
for c,k,v in sorted(out): print(c,k,[(i,sorted(names[i])[:2],{l:(len(x),min(x),max(x)) for l,x in span[i].items()}) for i in sorted(v)])
