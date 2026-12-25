import json,collections,sys
T=sys.argv[1]; al=json.load(open(T+"/data/team_aliases/api_football.json")); cats={v["league"]:v["category"] for v in json.load(open(T+"/data/identity_categories.json"))["competitions"].values() if v["status"]=="approved"}
by=collections.defaultdict(list)
for l,es in al.items():
    for p,e in es.items():
        if isinstance(e,dict) and e.get("status") in("approved","auto_verified") and (cats.get(l) or "").startswith("national"): by[p].append((l,cats[l],e["canonical"],e.get("name")))
two=[(p,v) for p,v in by.items() if len({c for _,c,_,_ in v})>1]; print("国家队编号",len(by),"批在两种类别里的",len(two)); [print(x) for x in two[:12]]
print("同一编号两个中文名",[(p,v) for p,v in by.items() if len({n for _,_,n,_ in v})>1][:5])
age=lambda c:c.split("/")[2]; print("年龄段跨了的",[(p,[(l,c) for l,c,_,_ in v]) for p,v in two if len({age(c) for _,c,_,_ in v})>1][:8])
