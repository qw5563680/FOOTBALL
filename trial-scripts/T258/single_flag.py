"""竞彩「单关」标志：清单里的 bettingSingle 和官方赛果页的 bettingSingle 对一遍。用法：python3 -I single_flag.py <jcres.json> <清单 csv…>"""
import json,sys,collections,csv
csv.field_size_limit(10**8)
res={str(r['matchId']):r for r in json.load(open(sys.argv[1]))}
cat={}
for p in sys.argv[2:]:
    for r in csv.DictReader(open(p,encoding='utf-8')):
        try: pools=json.loads(r['poolList'] or '[]')
        except Exception: continue
        if not isinstance(pools,list): continue
        m=cat.setdefault(r['match_id'][3:],dict(day=r['business_date'],n=r['jc_num'],lg=r['league'],home=r['home'],away=r['away'],had=set(),hhad=set(),had_allup=set()))
        for x in pools:
            c=str(x.get('poolCode','')).lower()
            if c in('had','hhad') and 'bettingSingle' in x: m[c].add(x['bettingSingle'])
            if c=='had' and 'bettingAllup' in x: m['had_allup'].add(x['bettingAllup'])
both=[k for k in cat if k in res]
print('清单场',len(cat),'两边都有',len(both))
c=collections.Counter((max(cat[k]['had'],default=None),max(cat[k]['hhad'],default=None),res[k].get('bettingSingle')) for k in both)
for k,v in c.most_common(): print('胜平负单关,让球单关,赛果页',k,v)
mon=collections.defaultdict(collections.Counter)
for v in cat.values(): mon[v['day'][:7]][max(v['had'],default=None),max(v['hhad'],default=None)]+=1
for k in sorted(mon): print(k,dict(mon[k]))
print('allup',collections.Counter(tuple(sorted(v['had_allup'])) for v in cat.values()))
print('变过',sum(len(v['had'])>1 for v in cat.values()),sum(len(v['hhad'])>1 for v in cat.values()))
