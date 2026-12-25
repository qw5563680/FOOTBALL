import json,sys,sqlite3,pathlib,collections
sys.path.insert(0,"tree45/src")
from zucai.identity_inventory import inventory
T=pathlib.Path("tree45/data"); f=T/"team_aliases/api_football.json"; al=json.loads(f.read_bytes()); cats={v["league"]:v["category"] for v in json.loads((T/"identity_categories.json").read_bytes())["competitions"].values() if v["status"]=="approved"}
q=sqlite3.connect("file:a/zucai.db?mode=ro",uri=True); inv=inventory(q,al); n=0; done=collections.Counter()
for r in inv.clubs.review_rows():
    if r["section"]=="rejected":
        lg,pid=r["league"],r["provider_team_id"]
        if r["reason"].startswith("国别不符") and lg!="国际友谊赛": continue
        origin=[al[o][pid] for o in al if isinstance(al[o].get(pid),dict) and al[o][pid].get("status") in("approved","auto_verified")]
        cat=(origin[0].get("binding_scope") or {}).get("category")
        if cat is None: cat="club/men/senior/first"
        al.setdefault(lg,{})[pid]=dict(name=origin[0].get("name"),canonical=origin[0]["canonical"],status="approved",approved_by="qw5563680",approved_utc="2026-12-14T14:40:00Z",approval_pr="https://github.com/qw5563680/FOOTBALL/pull/438",binding_scope=dict(leagues=[lg],category=cat),evidence=[]); n+=1; done[(lg,cat,cats.get(lg))]+=1
f.write_text(json.dumps(al,ensure_ascii=False,indent=2)+"\n"); print(n); [print(k,v) for k,v in done.items()]
