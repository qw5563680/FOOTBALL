import sys,pathlib,time,sqlite3; sys.path.insert(0,sys.argv[1]+"/src")
from zucai.sources import apif_reconcile as R
db=pathlib.Path(sys.argv[2])
for i in (0,1):
    t=time.time(); r=R.reconcile(db,f"t497-{i}"); print(i,{k:v for k,v in r.items() if isinstance(v,(int,str))},round(time.time()-t,1),"秒",flush=True)
q=sqlite3.connect(f"file:{db}?mode=ro",uri=True); n=dict(q.execute("select id,name from teams"))
for t in (657,755,660,874,661,719,669,710,671,760,659,665,666,672): print(t,n.get(t),q.execute("select count(*) from matches where home_team_id=? or away_team_id=?",(t,t)).fetchone()[0],end="；")
print()
for i,nm in n.items():
    if nm in("BSC Young Boys","Antwerp","Shakhtar Donetsk","Qarabag","Pafos","贝红星","布斯巴达","赫罗纳","阿拉木图凯拉特"): print(i,nm,q.execute("select league,source,count(*) from matches where home_team_id=? or away_team_id=? group by 1,2",(i,i)).fetchall())
