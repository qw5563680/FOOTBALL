import json,sys,sqlite3
D="<草稿目录>/m1225/t237/"
for f in ("api_football","football_data_org"):
    p=json.load(open(D+f"p497_{f}.json")); m=json.load(open(D+f"full/data/team_aliases/{f}.json")); t=json.load(open(D+f"t497/data/team_aliases/{f}.json")); n=0
    for l,es in p.items():
        for k,e in es.items():
            if k not in m.get(l,{}): t.setdefault(l,{})[k]=e; n+=1
    open(D+f"t497/data/team_aliases/{f}.json","w").write(json.dumps(t,ensure_ascii=False,indent=2)+"\n"); print(f,"加",n)
q=sqlite3.connect(D+"e497/data/zucai.db")
for n in ("BSC Young Boys","Antwerp","Shakhtar Donetsk","Qarabag","Pafos"): q.execute("insert into teams(name,aliases) values(?,'[]')",(n,))
q.commit(); print(q.execute("select id,name from teams order by id desc limit 5").fetchall())
