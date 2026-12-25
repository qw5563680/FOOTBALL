"""副本上试：杯赛那一步一开（程序自己认），旧比赛还没并的时候，新比赛、旧比赛的赛果收不收得进。只写自己的副本。"""
import sys,json,collections,copy
from datetime import datetime,timedelta,timezone
from pathlib import Path
from sqlalchemy import select
from zucai.db import get_engine,session_scope
from zucai.models import Match,Team
from zucai.sources import apif_ingest as A
from zucai.identity_inventory import inventory
import sqlite3
db=Path(sys.argv[1]); al=json.loads(Path(A.__file__).parents[3].joinpath("data/team_aliases/api_football.json").read_bytes())
q=sqlite3.connect(f"file:{db}?mode=ro",uri=True); inv=inventory(q)
wait=[r for r in inv.clubs.review_rows() if r["section"]=="cup_wait" and not r.get("clash")]
print("等轮次、不撞车",len(wait))
from collections import Counter
eng=get_engine(db); out=Counter(); ex={}
with session_scope(eng) as s:
    idx=A._Teams(s,al)
    idx.automatic={(r["league"],r["provider_team_id"]):{"canonical":r["canonical"]} for r in wait}
    for r in wait:
        try:
            side=idx.resolve(s,r["league"],int(r["provider_team_id"]),kickoff_utc="2027-01-10T12:00:00+00:00")
            out["收进去了"]+=1
        except Exception as e:
            k=type(e).__name__+"："+str(e).split("team:")[-1].split(" ",1)[-1]
            out[k]+=1; ex.setdefault(k,(r["league"],r["provider_team_id"],r["canonical"],str(e)))
    s.rollback()
print(out); print(ex)
# 接下来 30 天、60 天里这些组还有几场没踢的
now="2026-12-26"; rows=q.execute("select match_id,league,home_team_id,away_team_id,kickoff_utc,status from matches where kickoff_utc>=? and status='scheduled'",(now,)).fetchall()
tid={r["provisional_team_row_id"]:r["provider_team_id"] for r in wait}; key={(r["league"],r["provisional_team_row_id"]) for r in wait}
c=Counter(); g=set()
for m,l,h,a,k,st in rows:
    if (l,h) in key or (l,a) in key:
        d=(datetime.fromisoformat(k.replace("Z","+00:00"))-datetime(2026,12,26,tzinfo=timezone.utc)).days
        c["7天内" if d<7 else "8到30天" if d<30 else "30天以后"]+=1; g.add(l)
print("已经排好、还没踢的场数",c,sorted(g))
