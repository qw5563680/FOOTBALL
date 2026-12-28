"""巴甲 europe_ceiling 8 改 9：开球前那一刻的「理论上已无争夺目标」翻了几边。只读。用法：python count_flip.py <db>"""
import sys, sqlite3, collections
from dataclasses import replace
import pandas as pd
from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
from zucai.predict.seasons import season_for
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
names = dict(db.execute("select id,name from teams"))
rows = db.execute("""select m.match_id,m.kickoff_utc,m.home_team_id,m.away_team_id,r.home_goals,r.away_goals,r.available_utc,
 (select round_label from match_rounds x where x.match_id=m.match_id limit 1), m.source
 from matches m join results r on r.match_id=m.match_id where m.league='巴甲' and m.status='finished'
 and r.home_goals is not null order by m.kickoff_utc""").fetchall()
pref = {"jc":0,"fd":1,"fdorg":2,"apif":3}
best = {}
for r in rows:
    key = (r[1][:10], r[2], r[3])
    if key not in best or pref.get(r[8],9) < pref.get(best[key][8],9): best[key]=r
games=[]
for r in best.values():
    k=pd.Timestamp(r[1]); k = k.tz_localize("UTC") if k.tzinfo is None else k.tz_convert("UTC")
    games.append(dict(match_id=r[0],league="巴甲",kickoff_utc=k,available_utc=k+pd.Timedelta(hours=3),round_name=r[7],
      home=names[r[2]],away=names[r[3]],home_id=r[2],away_id=r[3],home_goals=r[4],away_goals=r[5]))
zones=read_league_zones()
z8={k:v for k,v in zones.items() if k[0]=="巴甲"}
z9={k:replace(v,europe_ceiling=9) for k,v in z8.items()}
t8=LeagueTables(games,z8); t9=LeagueTables(games,z9)
c=collections.Counter(); sides=collections.Counter(); ex=[]
other=0
for g in games:
    s=season_for(g["kickoff_utc"],"巴甲")
    if ("巴甲",s) not in z8: continue
    for side in ("home","away"):
        a=t8.context(g,side,g["kickoff_utc"]); b=t9.context(g,side,g["kickoff_utc"])
        if a is None or b is None:
            sides[s,"没表"]+=1; continue
        sides[s,"有表"]+=1
        if a["mathematically_no_stakes"]: sides[s,"8时无目标"]+=1
        if b["mathematically_no_stakes"]: sides[s,"9时无目标"]+=1
        d={k for k in a if a[k]!=b[k]}
        if d-{"mathematically_no_stakes","no_stakes"}: other+=1
        if a["mathematically_no_stakes"]!=b["mathematically_no_stakes"]:
            c[s,a["mathematically_no_stakes"],b["mathematically_no_stakes"]]+=1; ex.append((g["match_id"],g[side],a["rank"],a["remaining"]))
for k in sorted(c): print(k,c[k])
print("别的栏变了的边",other)
for s in sorted({k[0] for k in sides}): print(s,{k[1]:v for k,v in sides.items() if k[0]==s})
print(ex)
