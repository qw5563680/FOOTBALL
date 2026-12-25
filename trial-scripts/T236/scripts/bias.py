"""升上来的队、降下来的队：算出来的每场分和真拿到的分差多少；英超单列。用法：bias.py <结果 pkl>"""
import collections,pickle,sys
import numpy as np
DAY=86400*10**9; T={"英冠":"英超","英甲":"英冠","德乙":"德甲","德丙":"德乙","法乙":"法甲","荷乙":"荷甲","葡甲":"葡超","日乙":"日职","韩职K2":"韩职","挪甲":"挪超","瑞典超甲":"瑞超"}
low={h:l for l,h in T.items()}; prob=collections.defaultdict(dict); info={}
for n,_,rows,*_x in pickle.load(open(sys.argv[1],"rb")):
    for m,l,k,h,a,hg,ag,ph,pd,pa,*r in rows: prob[n][m]=(ph,pd,pa); info[m]=(l,k.value,h,a,hg,ag)
allrows=pickle.load(open("<训练行 pkl 的路径>","rb"))
seen=collections.defaultdict(list)
for r in allrows:
    if r["league"] in T or r["league"] in low:
        for t in (r["home_id"],r["away_id"]): seen[(t,r["league"])].append(r["kickoff_utc"].value)
for v in seen.values(): v.sort()
import bisect
def was(t,l,k):
    v=seen.get((t,l)); 
    if not v: return False
    i=bisect.bisect_left(v,k); return i>0 and k-v[i-1]<365*DAY
ms=[m for m in info if all(m in p for p in prob.values())]
def run(title,ok):
    for n in prob:
        w=d=W=E=0; k=0; pts=[]
        for m in ms:
            l,t,h,a,hg,ag=info[m]
            for home,team in ((1,h),(0,a)):
                if not ok(l,t,team): continue
                p=prob[n][m]; s=(hg-ag) if home else (ag-hg); w+=p[0] if home else p[2]; d+=p[1]; W+=s>0; E+=s==0; k+=1
        print(f"{title} {n}: {k} 队次，每 100 场算赢 {100*w/k:.1f}、真赢 {100*W/k:.1f}；每场分 算 {(3*w+d)/k:.3f}、真 {(3*W+E)/k:.3f}，差 {(3*w+d-3*W-E)/k:+.3f}")
def up(l,t,team): return l in low and was(team,low[l],t)
def dn(l,t,team): return l in T and was(team,T[l],t)
run("升上来的队（11 个联赛）",up); run("降下来的队",dn); run("升上英超的队",lambda l,t,x: l=="英超" and up(l,t,x)); run("英超别的队",lambda l,t,x: l=="英超" and not up(l,t,x))
