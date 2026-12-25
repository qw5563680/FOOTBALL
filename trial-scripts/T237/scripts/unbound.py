import sqlite3,json,collections,re
D="<草稿目录>/m1225/"
db=sqlite3.connect(f"file:{D}nm111/lib/data/zucai.db?mode=ro&immutable=1",uri=True); al=json.load(open(D+"t237/api_main.json"))
lab={}; bound=set(); name={}
for i,n,a in db.execute("select id,name,aliases from teams"):
    name[i]=n; lab.setdefault(n.casefold(),i)
    for x in json.loads(a or "[]"):
        lab.setdefault(x.casefold(),i)
        if x.startswith("apif:") and ":team:" in x: bound.add(x)
idx=collections.defaultdict(collections.Counter); src=collections.Counter()
for l,h,a,ht,at,m,k in db.execute("select league,home_provider_id,away_provider_id,home_team_id,away_team_id,match_id,kickoff_utc from apif_fixture_index"):
    idx[l,str(h)][ht]+=1; idx[l,str(a)][at]+=1
c=collections.defaultdict(collections.Counter); zero=[]
for l,es in al.items():
    for pid,e in es.items():
        if e.get("status") not in("approved","auto_verified") or f"apif:{l}:team:{pid}" in bound: continue
        t=lab.get((e.get("canonical") or "").casefold()); g=idx.get((l,pid),{})
        n=g.get(t,0) if t else 0; other=sum(v for k,v in g.items() if k!=t)
        k="库里没有这支正式队" if not t else "靠技术数据那条线对上过" if n and not other else "对上过、也对上过别的队" if n else "没有任何比赛印证"
        c[e["status"]][k]+=1
        if k!="靠技术数据那条线对上过": zero.append((l,pid,e.get("canonical"),k,n,other))
for s,x in c.items(): print(s,sum(x.values()),dict(x))
print(collections.Counter((z[0],z[3]) for z in zero)); print(zero[:70])
