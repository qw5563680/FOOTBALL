"""没有正式名字、只有一份临时身份的队：在联赛里的、只在杯赛里的各多少；和别的来源重的有没有。只读。"""
import collections,sqlite3,sys,pathlib,json
from zucai.identity_inventory import inventory
from zucai.predict.goal_pricing.same_level_form import competition_kind
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); inv=inventory(db); name=dict(db.execute("select id,name from teams"))
temp={t:k for k,t in inv.temporary.items()}; lone=set(temp)-set(inv.split)
per=collections.defaultdict(collections.Counter); ten=set()
for m,l,h,a in db.execute("select match_id,league,home_team_id,away_team_id from matches"):
    for t in (h,a):
        if t in lone: per[t][l]+=1
kind={}
def k(l):
    try: return competition_kind(l)
    except Exception: return "?"
inl={t for t,c in per.items() if any(k(l)=="league" for l in c)}
print("临时身份",len(temp),"其中一支记成两份",len(inv.split),"只有一份",len(lone),"有比赛的",len(per),"；在联赛里出现过的",len(inl),"只在杯赛、友谊赛等里的",len(per)-len(inl))
by=collections.defaultdict(lambda:[0,0])
for t in inl:
    for l,n in per[t].items():
        if k(l)=="league": by[l][0]+=1; by[l][1]+=n
print("联赛里：",sorted(by.items(),key=lambda x:-x[1][1]))
