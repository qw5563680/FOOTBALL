import json,sys,collections
S=json.load(open(sys.argv[1])); C=collections.Counter(); D=collections.Counter(); ex=[]
for x in S:
    if isinstance(x['later'],str): continue
    a,b=x['day'],x['later']
    k='一样' if (a or {}).get('kickoff_utc')==(b or {}).get('kickoff_utc') else '当天没有、事后有' if a is None else '当天有、事后没有' if b is None else '不是同一场'
    C[k]+=1
    if a is None and b: D[int(float(b['days']))]+=1
    if k in('当天有、事后没有','不是同一场'): ex.append((x['sha'][:8],x['league'],x['match_id'],x['side'],a and (a['league'],a['kickoff_utc'][:16]),b and (b['league'],b['kickoff_utc'][:16])))
print(dict(C)); print('当天看不见的，那场在几天后', sorted(D.items()))
for e in ex[:12]: print(e)
big=('英超','西甲','意甲','德甲','法甲','荷甲','葡超','英冠','法乙')
for name,sel in (('九个大联赛',lambda x:x['league'] in big),('其余',lambda x:x['league'] not in big)):
    r=[x for x in S if not isinstance(x['later'],str) and sel(x)]
    print(name,len(r),'边，当天知道',sum(x['day'] is not None for x in r),'事后知道',sum(x['later'] is not None for x in r))
