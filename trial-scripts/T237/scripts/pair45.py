"""45 组少年队、女足、友谊赛：批过的那个赛事的类别 → 又记了一份的赛事的类别；名字里带没带 U 几、W。"""
import sys,json,sqlite3,pathlib,collections,re
T=pathlib.Path(sys.argv[1]); sys.path.insert(0,str(T/"src"))
from zucai.identity_inventory import inventory
al=json.loads((T/"data/team_aliases/api_football.json").read_bytes()); cats={v["league"]:v["category"] for v in json.loads((T/"data/identity_categories.json").read_bytes())["competitions"].values() if v["status"]=="approved"}
q=sqlite3.connect(f"file:{sys.argv[2]}?mode=ro",uri=True); inv=inventory(q,al); out=collections.defaultdict(list)
for r in inv.clubs.review_rows():
    if r["section"]!="rejected": continue
    lg,pid=r["league"],r["provider_team_id"]
    if r["reason"].startswith("国别不符"): continue
    o=sorted({(l,(al[l][pid].get("binding_scope") or {}).get("category") or cats.get(l)) for l in al if isinstance(al[l].get(pid),dict) and al[l][pid].get("status") in("approved","auto_verified")})
    nm=next(al[l][pid].get("name") for l,_ in o)
    out[tuple(sorted({c for _,c in o})),cats.get(lg),lg].append((pid,nm,r["canonical"],[l for l,_ in o],len(r["matches"]),r["reason"]))
for (a,b,lg),v in sorted(out.items(),key=lambda x:-len(x[1])): print(len(v),"组",sum(x[4] for x in v),"场 |"," / ".join(a),"→",b,"|",lg,"|",collections.Counter(x[5] for x in v).most_common(2),"|",[(x[0],x[1],x[2],"、".join(x[3])) for x in v[:4]])
