"""拿补采 236 真存下的 3,594 行和原件包，走一遍参考改法的 reread，再和自己写的数法比。只读、断网。
用法：real.py <half 目录> <raw 目录> <off.json>"""
import collections,json,shutil,sys,time
from pathlib import Path
from zucai.stats_fixture_repair import fixture_originals
from zucai.stats_halves import HalfStore,reread
from zucai.sources.apif_stats import STAT_TYPES
half,raw,off=Path(sys.argv[1]),Path(sys.argv[2]),json.load(open(sys.argv[3]))
class Local:
    n=0
    def download(self,tag,name,dest): Local.n+=1; shutil.copyfile(raw/name,dest); return dest
store=HalfStore(half); before=dict(store.rows); t=time.time()
with fixture_originals(store.packages,Local()) as read: counts=reread(store,read)
print('重读',counts,'取了几包',Local.n,round(time.time()-t,2),'秒；改了几个月份',sorted(store.changed))
KEY={label:key for label,(key,_) in STAT_TYPES.items()}; place={key:i for i,(key,_) in enumerate(STAT_TYPES.values())}
bad=collections.Counter(); kinds=collections.Counter()
for n,row in store.rows.items():
    old=before[n]; want=off.get(str(n))
    if want is None: bad['没事的变了']+=row!=old; continue
    if not old.mature: kinds['里头没满 14 天就问的']+=1
    if len(want)>3: bad['四项以上没退']+=row.outcome!='refused'; kinds['四项以上，照旧不用']+=1; kinds['四项以上里还会再问一次的']+=not row.mature; continue
    kinds['只空一到三项']+=1; bad['该有数的没有']+=row.outcome!='ok'
    names={f'{s}:{KEY[k]}' for s,k,_ in want}; bad['名字不对']+=set(row.reason.split('空着：')[1].split('、'))!=names
    for side,vectors in (('home',(row.home_first,row.home_second)),('away',(row.away_first,row.away_second))):
        for key,i in place.items():
            if f'{side}:{key}' in names: bad['该空的没空']+=any(v[i] is not None for v in vectors)
print(dict(kinds)); print('不对的',{k:v for k,v in bad.items() if v} or 0)
def values(r): return sum(v is not None for vec in r[11:15] for v in vec)
print('这些场一场平均几个数',round(sum(values(store.rows[int(k)]) for k,v in off.items() if store.rows[int(k)].outcome=='ok')/max(1,sum(store.rows[int(k)].outcome=='ok' for k in off)),1),'；别的有数的场',round(sum(values(r) for k,r in before.items() if r.outcome=='ok')/sum(r.outcome=='ok' for r in before.values()),1))
again=HalfStore(half); again.rows=dict(store.rows)
with fixture_originals(store.packages,Local()) as read: print('再读一遍',reread(again,read))
