"""库里现成的几样各有多少（只读）。用法：python3 -I cover.py <zucai.db>"""
import sqlite3,sys,time,json
db=sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1',uri=True)
db.execute('pragma temp_store=memory'); t=time.time()
def q(s,*a):
    r=db.execute(s,a).fetchall(); print(f'[{time.time()-t:5.0f}s]',s[:150].replace('\n',' ')); [print('   ',*x) for x in r[:40]]; return r
q("select role,count(*),count(distinct provider_fixture_id),sum(player_id is not null),sum(position is not null),sum(formation is not null) from match_lineups group by role")
q("select substr(m.kickoff_utc,1,4) y, l.role, count(distinct l.provider_fixture_id||l.side) from match_lineups l join matches m on m.match_id=l.match_id group by y,l.role order by y,l.role")
q("select event_type,count(*),count(distinct provider_fixture_id) from match_events group by event_type order by 2 desc")
