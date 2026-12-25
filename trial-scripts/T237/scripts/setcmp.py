import sqlite3,sys,json
def load(p):
    q=sqlite3.connect(f"file:{p}?mode=ro",uri=True); return dict((r[0],(r[1],frozenset(json.loads(r[2])))) for r in q.execute("select id,name,aliases from teams"))
a,b=load(sys.argv[1]),load(sys.argv[2]); d=[k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)]
print("球队（别名不看先后）不同",len(d),[(k,a.get(k),b.get(k)) for k in d[:5]])
