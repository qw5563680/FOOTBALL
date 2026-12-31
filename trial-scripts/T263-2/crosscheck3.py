"""参考改法 t263_transfers.py 和量的时候用的 worth2.py（第 4 套数法）对一遍，再查差在哪：2025-08 以前每一个队次。只读、断网。
第一遍照原样；第二遍把同一个人同一天几条的「几时知道」都换成最晚那一条的（worth2.py 就是这么并的），看差的那几十处是不是全没了。
程序没有数、脚本有数的，数一数是不是这家球队在开球以前没在名单里出现过。
用法：python -B crosscheck2.py <src> <目录（xi.pkl、mins.pkl、dl/player_transfers.jsonl.zst）> <worth4.pkl>"""
import sys,json,io,pickle,time,collections,bisect
sys.path.insert(0,sys.argv[1])
import pandas as pd, zstandard, numpy as np
from types import SimpleNamespace as NS
from zucai.predict.goal_pricing.t263_transfers import FIELDS, TransferHistory, _NEVER
from zucai.predict.base import utc
from zucai.stats_people_store import PEOPLE_COLUMNS
t0=time.time(); d=sys.argv[2]; cols=list(PEOPLE_COLUMNS['player_transfers']); at=[cols.index(f) for f in FIELDS]; raw=[]
with open(d+'/dl/player_transfers.jsonl.zst','rb') as f, zstandard.ZstdDecompressor().stream_reader(f) as s:
    for line in io.TextIOWrapper(s,encoding='utf8'): r=json.loads(line); raw.append([r[i] for i in at])
xi=[r for r in pickle.load(open(d+'/xi.pkl','rb')) if r[0]<'2025-08-01']; mins=pickle.load(open(d+'/mins.pkl','rb')); old={r[0]:r for r in pickle.load(open(sys.argv[3],'rb'))}
numbers={}
for r in xi:
    for team,side in ((r[3],r[5]),(r[4],r[6])):
        if side[2] is not None: numbers[team]=side[2]
def run(raw,label):
    H=TransferHistory(raw,numbers); hist=collections.defaultdict(list)
    def recent(team,when):
        g=hist.get(team,()); i=bisect.bisect_left(g,when,key=lambda x:x.kickoff); return g[max(0,i-10):i][::-1]
    diff=collections.Counter(); memo={}; worst=[]; L=[]; C=[]
    for r in xi:
        kick=pd.Timestamp(r[0]).tz_convert('UTC') if pd.Timestamp(r[0]).tzinfo else pd.Timestamp(r[0],tz='UTC'); got=mins.get(r[1],{}); new=[]
        for j,(team,(st,bench,tid)) in enumerate(((r[3],r[5]),(r[4],r[6]))):
            games=recent(team,kick); gone=H.gone(team,kick,games); v,who=H.evidence(team,kick,games,gone,None,recent,memo); w=old[r[1]][5+j]
            if who is not None: L.append(v['left_minutes']); C.append(v['joined_minutes'])
            if (w is None)!=(who is None):
                club=H.numbers.get(team); first=H._listed.get(club,_NEVER); diff['只脚本有数：'+('没有接口编号' if club is None else '这家球队到开球还没在名单里出现过' if first>=kick.value else '别的原因') if who is None else '只程序有数']+=1
            elif w is not None:
                a=(v['left_minutes'],len(gone),v['joined_minutes'],len(who['joined'])); e=max(abs(a[0]-w[0]),abs(a[2]-w[2])); diff['两边都有']+=1; diff['人数不同']+=a[1]!=w[1] or a[3]!=w[3]; diff['差过千分之一']+=e>1e-3
                if e>1e-3 or a[1]!=w[1] or a[3]!=w[3]: worst.append((round(e,3),r[1],r[0][:10],r[2],team,a[1],int(w[1]),a[3],int(w[3])))
            if len(st)==11:
                ids={p for p,_ in st}|{p for p,_ in bench}; new.append((team,NS(kickoff=kick,starters=tuple(p for p,_ in st),bench=tuple(p for p,_ in bench),minutes={p:got[p] for p in ids if p in got})))
        for team,g in new: hist[team].append(g)
    print(label,dict(diff),'；走的平均',np.mean(L).round(3),'来的平均',np.mean(C).round(3),round(time.time()-t0),'秒',flush=True)
    for w in sorted(worst,reverse=True)[:4]: print('  ',w)
import zucai.predict.goal_pricing.t263_transfers as M; M.JOINED_DAYS=364; run(raw,'来的往回数 364 个整天（脚本是「开球时刻往前 365 天」，零头不算一天）'); sys.exit()
late=collections.defaultdict(str); norm=lambda s:utc(s).isoformat()
for r in raw:
    if not r[5] and r[2]!=r[3]: k=(r[0],r[1]); late[k]=max(late[k],norm(r[4]))
run([[*r[:4],late.get((r[0],r[1]),norm(r[4])),r[5]] for r in raw],'同一天的几条都算最晚那条才知道')
