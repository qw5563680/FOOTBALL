"""各类比赛平局报得准不准（2023-07 到 2025-07，新模型照 T268、T269 的写法，每月只拿以前的比赛学）。赛事分类用程序自己的 competition_kind。
90 分钟比分查不到、但肯定打平了的（T261 名单草稿里的 unknown_90）按平算；记错队的不算。
kinds275.py <src> <table.npz> <tiec.npz> <M.npz> <y3b.npz> <T261 名单草稿.json>"""
import json,sys
from collections import Counter
import numpy as np
sys.path.insert(0,sys.argv[1])
from zucai.predict.goal_pricing.same_level_form import competition_kind
T=np.load(sys.argv[2]); K=np.load(sys.argv[3]); Z=np.load(sys.argv[4]); Y=np.load(sys.argv[5]); idx=Z['idx']; C=T['competition'][idx]; L=Z['L'].astype(bool); use=Y['ok'][idx]; y=(Y['h']==Y['a'])[idx].astype(float); tie=K['tie'][idx]
D=json.load(open(sys.argv[6],encoding='utf-8')); D={r['match_id']:r['kind'] for r in next(v for v in D.values() if isinstance(v,list))}; unk=np.array([D.get(m)=='unknown_90' for m in T['match'][idx].tolist()]); y[unk]=1; use=use|unk; print('查不到比分、按平算的',int(unk.sum()),'其中是第二场（头一场分胜负）的',int((unk&(tie==2)).sum()))
use&=~(unk&(tie==2))
kind={c:competition_kind(str(c)) for c in set(C.tolist())}; kd=np.array([kind[c] for c in C.tolist()]); print(Counter(kd.tolist()),sorted(set(Z['mon'].tolist()))[::len(set(Z['mon'].tolist()))-1])
def show(name,m):
    m=m&use; k=int(m.sum())
    if k: q=y[m].mean(); print(f'{name:<26}{k:6d} 场 真平 {100*q:5.1f} 报 {100*Z["pd"][m].mean():5.1f} ±{196*np.sqrt(q*(1-q)/k):4.1f}')
show('联赛',L); show('不是联赛',~L); show('不是联赛，除了第二场（头一场分胜负）',~L&(tie!=2)); show('两回合第二场，头一场分胜负',~L&(tie==2)); show('两回合第二场，头一场打平',~L&(tie==1))
for k in ('cup','uefa','national','other'): show(k+' 除了第二场',~L&(kd==k)&(tie!=2))
print('other 里头',Counter(C[~L&(kd=='other')].tolist()).most_common(14)); print('kind=league 但按非联赛学的',Counter(C[~L&(kd=='league')].tolist()).most_common(8))
