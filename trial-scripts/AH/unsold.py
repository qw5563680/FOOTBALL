"""竞彩没开、库里有的比赛一天有几场，其中付费接口的赛事目录标了「有赔率」的几场。只读。
用法：unsold.py <matches.jsonl> <赛事目录.json（12-26）> <league_map.json> <起> <止>"""
import sys,json,collections,datetime as dt
rows=[r for r in map(json.loads,open(sys.argv[1],encoding='utf-8')) if isinstance(r,list)]
cat=json.load(open(sys.argv[2],encoding='utf-8')); lm=json.load(open(sys.argv[3],encoding='utf-8')); lo,hi=sys.argv[4:6]
flag={}
for x in cat['response']:
    cur=[s for s in x['seasons'] if s.get('current')] or x['seasons'][-1:]
    flag[x['league']['id']]=bool(cur and cur[-1].get('coverage',{}).get('odds'))
num={e['project_name']:m['code'] for e in lm['competitions'] for m in e.get('mappings',[]) if m['provider']=='apif' and m.get('code')}
num.update({"英冠":40,"西国王杯":143,"葡甲":95,"德丙":80,"英足总杯":45,"法乙":62,"日天皇杯":102,"国际友谊赛":10,"巴甲":71,"丹超":119,"韩职K2":293,"挪甲":104})  # 表里没写编号的，照接口目录的编号补
def bj(k): return (dt.datetime.fromisoformat(k.replace('Z','+00:00'))+dt.timedelta(hours=8)).date().isoformat()
sold={(r[3],r[4],bj(r[5])) for r in rows if r[1]=='jc'}; seen={}; every=set()
for r in rows:
    d=bj(r[5])
    if lo<=d<=hi and r[7]!='cancelled':
        every.add((r[3],r[4],d))
        if (r[3],r[4],d) not in sold: seen[(r[3],r[4],d)]=r[2]
c=collections.Counter(seen.values()); yes=no=unk=0; ny=collections.Counter(); ye=collections.Counter()
for k,n in c.items():
    f=flag.get(int(num[k])) if k in num else None
    if f: yes+=n; ye[k]+=n
    elif f is None: unk+=n; ny['?'+k]+=n
    else: no+=n; ny[k]+=n
days=(dt.date.fromisoformat(hi)-dt.date.fromisoformat(lo)).days+1
print(lo,hi,'库里',len(every),'竞彩开了',len(every)-len(seen),'没开',len(seen),'其中目录标了有赔率',yes,'（一天 %.1f）'%(yes/days),'标没有',no,'查不到',unk); print('有',ye.most_common(24)); print('没有',ny.most_common(24))
