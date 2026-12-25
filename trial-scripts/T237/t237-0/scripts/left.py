"""并完还剩什么：重号编号数、按类分的组数和不重复比赛数。用法：left.py <库>"""
import sqlite3,sys,collections
from zucai.identity_inventory import inventory
db=sqlite3.connect(f"file:{sys.argv[1]}?mode=ro",uri=True); inv=inventory(db)
one=collections.defaultdict(set)
for m,l,h,a in db.execute("select match_id,league,home_team_id,away_team_id from matches"):
    for t in (h,a):
        if t in inv.split: one[l,str(inv.split[t])].add(m)
ex=set(inv.excluded); r={(x["league"],str(x["provider_team_id"])):x for x in inv.clubs.review_rows()}; K=collections.defaultdict(list)
for g,ms in one.items():
    if ms<=ex: k="登记了排除"
    else:
        x=r.get(g) or {}; k=x.get("section") or "没有"; k=k+("／国别" if k=="rejected" and str(x.get("reason","")).startswith("国别") else "")
    K[k].append(g)
print("重号编号",len(inv.split),"组",len(one),"涉及比赛",inv.matches); print({k:(len(v),len(set().union(*(one[g] for g in v)))) for k,v in K.items()}); print("登记了排除",K.get("登记了排除"))
