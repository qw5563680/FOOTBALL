import json,glob,sys,collections as C
S=sys.argv[1]; R={}
for f in glob.glob(S+'/o/*.jsonl'):
    for l in open(f,encoding='utf-8'):
        r=json.loads(l); R[r[0]]=r
m=json.load(open(S+'/league_map.json',encoding='utf-8'))['providers']['apif']; N={int(k):(v.get('config') or {}).get('league') or k for k,v in m.items()}
done=[r for r in R.values() if r[4] in('FT','AET','PEN')]; print(len(R),'场，踢完',len(done),'有裁判名',sum(bool(r[5]) for r in done))
yr=C.defaultdict(lambda:[0,0])
for r in done: yr[r[3][:4]][0]+=1; yr[r[3][:4]][1]+=bool(r[5])
print({y:(a,round(100*b/a)) for y,(a,b) in sorted(yr.items())})
lg=C.defaultdict(lambda:[0,0,0,0])
for r in done:
    x=lg[r[1]]; new=r[3]>='2023'; x[2*new]+=1; x[2*new+1]+=bool(r[5])
for k,(a,b,c,d) in sorted(lg.items(),key=lambda t:-t[1][2]): print(N.get(k,k),k,'｜2022 以前',a,f'{100*b/a:.0f}%' if a else '-','｜2023 起',c,f'{100*d/c:.0f}%' if c else '-')
