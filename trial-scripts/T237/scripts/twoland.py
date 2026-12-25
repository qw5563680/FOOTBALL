"""反过来查第二法：同一个接口编号，在两个国家的国内赛事里都踢过，或者国内赛事和洲际赛事不是一个洲 → 可能两支不同的队共用一个编号。只读。用法 twoland.py <库>"""
import collections,json,re,sqlite3,sys,pathlib
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True)
C={"英":"英超 英冠 英甲 英足总杯 英联赛杯 英锦标赛 英社区盾","德":"德甲 德乙 德丙 德国杯 德超杯","法":"法甲 法乙 法国杯 法超杯","西":"西甲 西乙 西国王杯 西超杯","意":"意甲 意大利杯 意超杯","荷":"荷甲 荷乙 荷兰杯 荷超杯","葡":"葡超 葡甲 葡萄牙杯","日":"日职 日乙 日天皇杯 日联赛杯 日超杯","韩":"韩职 韩职K2 韩国杯","挪":"挪超 挪甲 挪威杯","瑞典":"瑞超 瑞典超甲 瑞典杯","巴西":"巴甲 巴西杯","中":"中超","俄":"俄超","丹":"丹超","芬":"芬超","澳":"澳超","美":"美职","沙":"沙职"}
land={l:c for c,x in C.items() for l in x.split()}; UE=set("英德法西意荷葡挪俄丹芬")|{"瑞典"}
conf=lambda c:"欧" if c in UE else "亚" if c in {"日","韩","中","澳","沙"} else "南美" if c=="巴西" else "中北美"
CONT={"欧冠":"欧","欧罗巴":"欧","欧协联":"欧","欧超杯":"欧","亚冠精英":"亚","亚冠乙":"亚","中北美冠":"中北美","解放者杯":"南美","南球杯":"南美"}
tid=collections.defaultdict(set); nm={}
for i,n,al in db.execute("select id,name,aliases from teams"):
    nm[i]=n
    for x in [n,*json.loads(al or "[]")]:
        if m:=re.fullmatch(r"apif:(?:.+:)?team:(\d+)",x): tid[i].add(m[1])
per=collections.defaultdict(lambda:collections.defaultdict(list))
for m,l,k,h,a in db.execute("select match_id,league,kickoff_utc,home_team_id,away_team_id from matches where match_id like 'apif:%'"):
    for t in (h,a):
        for p in tid[t] or {"无编号:"+nm[t]}: per[p][l].append((k[:10],m))
unknown=collections.Counter(l for g in per.values() for l in g if l not in land and l not in CONT); print("没分国家也没分洲的赛事：",sorted(unknown)[:60])
n=0
for t,g in sorted(per.items()):
    lands={land[l] for l in g if l in land}; confs={conf(c) for c in lands}|{CONT[l] for l in g if l in CONT}
    if len(lands)>1 or len(confs)>1:
        n+=1; print(t,[nm[i] for i in tid if t in tid[i]],{l:(len(v),min(v)[0],max(v)[0],min(v)[1]) for l,v in g.items()})
print("一共",n,"个编号")
