"""把「要看清单」按 节／原因／赛事 数：组数、编号数、场数。只读。用法 table.py <库>（PYTHONPATH 指到要用的那棵程序树）"""
import collections,sqlite3,sys,pathlib
from zucai.identity_inventory import inventory
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); inv=inventory(db); rows=list(inv.clubs.review_rows())
per=collections.Counter(); one=collections.defaultdict(set)
for m,l,h,a in db.execute("select match_id,league,home_team_id,away_team_id from matches"):
    for t in (h,a):
        if t in inv.split: per[(inv.split[t],l)]+=1; one[(inv.split[t],l)].add(m)
S=collections.defaultdict(lambda:collections.defaultdict(list)); left=set(one)
for r in rows: S[(r["section"],r["reason"].split("，")[0])][r["league"]].append(r["provider_team_id"]); left.discard((r["provider_team_id"],r["league"]))
print("一共",len(inv.split),"个编号，",inv.matches,"场；清单",len(rows),"组")
for k,v in sorted(S.items(),key=lambda x:-sum(map(len,x[1].values()))):
    g=sum(map(len,v.values())); ids={p for x in v.values() for p in x}; ms=set().union(*(one.get((p,l),set()) for l,x in v.items() for p in x))
    print("\n",k,g,"组",len(ids),"个编号",len(ms),"场")
    for l,x in sorted(v.items(),key=lambda y:-len(y[1])): print("   ",l,len(x),"组",len(set().union(*(one.get((p,l),set()) for p in x))),"场", " ".join(x) if len(x)<4 else "")
print("\n不在清单里、可记成两份的：",[(p,l,len(one[(p,l)])) for p,l in sorted(left)][:30])
