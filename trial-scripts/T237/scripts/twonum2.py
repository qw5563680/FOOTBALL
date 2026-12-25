"""接口同队两个号，洲际赛和国家队赛事也算：英文名归一后一样、编号不同、同一个赛事里都出现过（或都在洲际赛里）。只读"""
import collections,csv,json,re,sqlite3,sys,pathlib,unicodedata
root=pathlib.Path(sys.argv[2]); lib=pathlib.Path(sys.argv[1]); db=sqlite3.connect(f"file:{lib.resolve()}?mode=ro",uri=True)
names=collections.defaultdict(set); where=collections.defaultdict(set)
for r in csv.DictReader((lib.parent/"state/audit/apif_unmatched_teams.csv").open(encoding="utf-8")): names[r["team_id"]].add(r["english_name"]); where[r["team_id"]].add(r["league"])
for l,t in json.loads((root/"data/team_aliases/api_football.json").read_bytes()).items():
    for k,v in t.items(): names[k].add(v.get("name") or ""); where[k].add(l)
CONT={"欧冠","欧罗巴","欧协联","欧超杯","亚冠精英","亚冠乙","中北美冠","解放者杯","南球杯","俱世界杯","国际足联洲际杯"}
def norm(n):
    n=unicodedata.normalize("NFKD",n).encode("ascii","ignore").decode().lower(); n=re.sub(r"[^a-z0-9 ]"," ",n)
    w=[x for x in n.split() if x not in {"fc","cf","sc","ac","afc","cd","sv","fk","bk","club","de","the","al"}]; return " ".join(sorted(w))
G=collections.defaultdict(set)
for i,ns in names.items():
    if where[i]&CONT:
        for n in ns: G[norm(n)].add(i)
tid={}
for i,n,al in db.execute("select id,name,aliases from teams"):
    for x in [n,*json.loads(al or "[]")]:
        if m:=re.fullmatch(r"apif:(?:.+:)?team:(\d+)",x): tid.setdefault(m[1],set()).add(i)
def span(p):
    c=collections.defaultdict(list)
    for t in tid.get(p,()):
        for l,k in db.execute("select league,kickoff_utc from matches where home_team_id=? or away_team_id=?",(t,t)): c[l].append(k[:10])
    return {l:(len(v),min(v),max(v)) for l,v in c.items()}
for k,v in sorted(G.items()):
    if len(v)>1 and k: print(k,[(p,sorted(names[p])[:2],span(p)) for p in sorted(v)])
