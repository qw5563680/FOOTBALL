"""杯赛那一步的前提：「杯赛等轮次」这些组，有多少场读得出轮次、多少组撞车。只读。用法 rounds.py <库>"""
import collections,sqlite3,sys,pathlib
from zucai.identity_inventory import inventory
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); inv=inventory(db); rows=[r for r in inv.clubs.review_rows() if r["section"]=="cup_wait"]
cols=[c[1] for c in db.execute("pragma table_info(match_rounds)")]; print(cols)
have={m for m,in db.execute("select match_id from match_rounds")}; print("有轮次的比赛",len(have))
T=collections.defaultdict(lambda:[0,0,0,0,0,0]); full=clash=both=0
for r in rows:
    ms={m["match_id"] for m in r["matches"]}; t=T[r["league"]]; no=ms-have
    t[0]+=1; t[1]+=len(ms); t[2]+=len(no); t[3]+=bool(no); c=bool(r.get("clash")); t[4]+=c; t[5]+=(not no and not c)
    full+=not no; clash+=c; both+=(not no and not c)
print("组",len(rows),"｜每一场都有轮次的组",full,"｜撞车的组",clash,"｜两样都没问题的组",both)
print("赛事｜组｜场次｜没轮次的场｜有没轮次场的组｜撞车组｜两样都没问题")
for l,t in sorted(T.items(),key=lambda x:-x[1][0]): print(l,*t,sep="｜")
