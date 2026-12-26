"""在副本上补记号或换规矩以后，用程序自己的重试把被「新别名未获核准」挡下的场重放一遍。断网、只动副本。
用法：PYTHONPATH=<程序树>/src python retry25.py <副本目录，里面有 zucai.db 和 state/> [mark]
带 mark：先给俱乐部赛事的老标签补记号（看补了记号会不会自己再试）；不带：只看换了程序的那棵树放不放得行（跳过「身份没变」）。"""
import collections,json,pathlib,re,sqlite3,sys,time
from datetime import UTC,date,datetime,timedelta
from zucai.identity_retry import OUTCOMES,PAGE_FIELDS,_retry,_save,collect_retry
from zucai.identity_retry_plan import PAGES,TARGETS,plan,rows
from zucai.sources.apif_command import ALIASES
root=pathlib.Path(sys.argv[1]); db=root/"zucai.db"; WHY="新别名未获核准"
A=json.loads(pathlib.Path(ALIASES).read_bytes())
def q(sql):
    c=sqlite3.connect(db); r=c.execute(sql).fetchall(); c.close(); return r
def show(tag,rep):
    print(tag,"页",len(rep["pages"]),dict(collections.Counter(p["skip"] or "要试" for p in rep["pages"])),[p["scope"] for p in rep["pages"] if not p["skip"]])
def matches():
    return {r[0]:r[1:] for r in q("select m.match_id,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id,home_goals,away_goals from matches m left join results r using(match_id)")}
rep,groups,prev=plan(db,root,date(2026,12,26)); show("起点",rep)
P={p["scope"]:{**{k:p[k] for k in PAGE_FIELDS if k in p},"run_id":"try","day":"2026-12-26","global_sha256":rep["global_sha256"],"attempts":1,"outcome":"做完","reason":"","seconds":0,**dict.fromkeys(OUTCOMES,0)} for p in rep["pages"]}
_save(root,PAGES,PAGE_FIELDS,{**prev,**P}); show("都没动",plan(db,root,date(2026,12,27))[0])
T={r["provider_match_id"]:r for r in rows(root,TARGETS) if WHY in r["reason"]}; before=matches()
if "mark" in sys.argv:
    c=sqlite3.connect(db); n=0
    for i,name,al in c.execute("select id,name,aliases from teams").fetchall():
        L=json.loads(al); add=[]
        for a in L:
            m=re.fullmatch(r"apif:(.+):team:(\d+)",a)
            if not m or name.startswith(("apif:","fdorg:","fd:","jc:")) or "t209:"+a in L: continue
            if (A.get(m[1],{}).get(m[2]) or {}).get("status") in ("approved","auto_verified"): continue
            E=[e for v in A.values() if isinstance(v,dict) and (e:=v.get(m[2])) and e.get("status") in ("approved","auto_verified")]
            if any("binding_scope" not in e for e in E) and all(e["canonical"]==name for e in E): add.append("t209:"+a)
        if add: n+=len(add); c.execute("update teams set aliases=? where id=?",(json.dumps(L+add,ensure_ascii=False),i))
    c.commit(); c.close(); print("补了记号",n); show("补了以后",plan(db,root,date(2026,12,27))[0])
    class Budget:
        def before_batch(self,now,n): return ""
    t0=time.time(); r=collect_retry(db,"try",Budget(),now=lambda: datetime(2026,12,27,2,tzinfo=UTC)+timedelta(seconds=time.time()-t0))
    print("重试",r["attempted"],"页",r["seconds"],"秒",r["stop"],"新增拦下",{k:dict(v) for k,v in r["audit_added"].items()}); N={x["provider_match_id"]:x for x in rows(root,TARGETS)}; res={i:N[i]["outcome"] for i in T}
else:
    res={}
    for p in rep["pages"]:
        m={f for f in groups[p["scope"]] if f in T}
        if m: res.update({f:o["outcome"] for f,o in _retry(db,p,m)[0].items()})
after=matches(); print("那几场",len(T),dict(collections.Counter(res.values())),dict(collections.Counter((T[i]["league"],o) for i,o in res.items())))
print("新进库",len(after.keys()-before.keys()),"没了",len(before.keys()-after.keys()),"改了",sum(before[k]!=after[k] for k in before.keys()&after.keys()))
