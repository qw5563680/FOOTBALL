import sys,json,sqlite3,pathlib,collections
T=pathlib.Path(sys.argv[1]); sys.path.insert(0,str(T/"src"))
from zucai.identity_clubs import ClubIndex
al=json.loads((T/"data/team_aliases/football_data_org.json").read_bytes())
q=sqlite3.connect(f"file:{sys.argv[2]}?mode=ro",uri=True)
x=ClubIndex(q,"fdorg",al)
print("fdorg 临时身份",len(x.temporary),"；各组",collections.Counter((r["section"],r["reason"],r["league"]) for r in x.decisions.values()))
print("临时身份的比赛",[(n,q.execute("select league,count(*),sum(kickoff_utc>'2026-12-26') from matches where home_team_id=? or away_team_id=? group by 1",(t,t)).fetchall()) for n,t in x.temporary.items()])
