import sqlite3,sys,pathlib,json,collections
from zucai.identity_inventory import inventory
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); inv=inventory(db); name=dict(db.execute("select id,name from teams"))
for r in inv.clubs.review_rows():
    if r["reason"].startswith("国别不符"):
        ms=[m["match_id"] for m in r["matches"]]; one=db.execute("select league,kickoff_utc,home_team_id,away_team_id from matches where match_id=?",(ms[0],)).fetchone()
        print(r["provider_team_id"],r["league"],r.get("display_name"),r["reason"],len(ms),ms[0],one[1][:10],name[one[2]],name[one[3]])
print("--- 类别不同／国家队那两类的队"); c=collections.defaultdict(list)
for r in inv.clubs.review_rows():
    if r["section"]=="rejected" and not r["reason"].startswith("国别不符"): c[(r["provider_team_id"],r.get("display_name"),r["reason"])].append(r["league"])
for k,v in c.items(): print(k,v)
print("--- 瑞典杯那 64 场"); cols=[x[1] for x in db.execute("pragma table_info(apif_fixture_index)")]; print(cols)
for pid in ("1548084","1545620","1553087"):
    e=db.execute("select evidence from apif_fixture_index where provider_fixture_id=?",(pid,)).fetchone(); print(pid, (e[0][:600] if e else None))
c=collections.Counter()
for m,k in db.execute("select m.match_id,m.kickoff_utc from matches m where m.league='瑞典杯'"): c[(k[:7],db.execute("select count(*) from match_rounds where match_id=?",(m,)).fetchone()[0])]+=1
print({k:v for k,v in sorted(c.items()) if k[0]>="2026"})
