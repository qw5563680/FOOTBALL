"""官方积分榜（探路明细）对程序自己算的表。只读、断网。
用法：PYTHONPATH=<程序树>/src python standings_check.py <库> <state/audit/standings_probe.json>
不靠队名：每队取「场次最多的那一行」，按（场次、积分、进球、失球）一行一行抵，抵不掉的才列。"""
import collections,json,sqlite3,sys
import pandas as pd
from zucai.predict.goal_pricing import league_standings as L
from zucai.predict.seasons import season_for
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True); probe=json.load(open(sys.argv[2])); zones=L.read_league_zones(); leagues={k[0] for k in zones}
name=dict(db.execute("select id,name from teams")); rounds=dict(db.execute("select match_id,round_label from match_rounds")); links=collections.defaultdict(set)
for a,b in db.execute("select provider_match_id,counterpart_id from result_source_links"): links[a].add(b); links[b].add(a)
rank={"jc":0,"fd":1,"fdorg":2,"apif":3}; rows=collections.defaultdict(list); used=set(); seen=collections.defaultdict(list)
q=db.execute("select m.match_id,m.source,m.league,m.home_team_id,m.away_team_id,m.kickoff_utc,r.home_goals,r.away_goals,r.available_utc,m.counterpart_id from matches m join results r using(match_id) where m.status='finished'").fetchall()
for m,src,lg,h,a,at,hg,ag,ok,cp in sorted((x for x in q if x[2] in leagues),key=lambda x:(rank.get(x[1],9),x[0])):
    key=(lg,season_for(at,lg)); t=pd.Timestamp(at)
    # 同一场只留一行：来源关系连着的、同联赛同主客 36 小时以内的
    if key not in zones or links[m]&used or cp in used or any(abs((t-s).total_seconds())<=36*3600 for s in seen[lg,h,a]): continue
    seen[lg,h,a].append(t); used.add(m); label=rounds.get(m) or rounds.get(cp) or next((rounds[o] for o in links[m] if o in rounds),None)
    rows[key].append(dict(match_id=m,league=lg,home_id=h,away_id=a,kickoff_utc=at,home_goals=hg,away_goals=ag,available_utc=ok or at,home=name[h],away=name[a],round_name=label))
tables=L.LeagueTables([r for v in rows.values() for r in v],zones); count=collections.Counter()
for s in probe["seasons"]:
    key=(s["league"],s["season"]); cp=tables._checkpoints.get(key); ours=cp[1][-1] if cp else None
    if ours is None: count["咱们的表停了"]+=1; print("咱们的表停了",key,"场次",len(rows[key])); continue
    best={}
    for t in (t for g in s["tables"] for t in g["teams"]):
        if t["team_id"] not in best or t["played"]>best[t["team_id"]]["played"]: best[t["team_id"]]=t
    A=collections.defaultdict(list); B=collections.defaultdict(list)
    for c in ours: A[c.played,c.points,c.scored,c.conceded].append(name[c.team])
    for t in best.values(): B[t["played"],t["points"],t["goals_for"],t["goals_against"]].append(t["name"])
    a=[(k,v) for k,v in A.items() if len(v)>len(B.get(k,()))]; b=[(k,v) for k,v in B.items() if len(v)>len(A.get(k,()))]
    same=lambda x,y: x[0][0]==y[0][0] and x[0][2:]==y[0][2:]
    kind="一样" if not a and not b else "只差积分" if len(a)==len(b) and all(any(same(x,y) for y in b) for x in a) else "进失球也差"; count[kind]+=1
    if kind=="只差积分": print(kind,key,[(x[1][0],y[1][0],y[0][1]-x[0][1]) for x in a for y in b if same(x,y)])
    elif kind!="一样": print(kind,key,"咱们",a[:8],"官方",b[:8])
print(dict(count))
