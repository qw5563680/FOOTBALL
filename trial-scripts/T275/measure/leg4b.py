"""把 T261 名单装上以后，再看两回合第二场平局多报没多报。leg4.py <table> <leg2.npz> <M.npz> <draft334.json> <shoot.csv> <出口>"""
import csv,json,sys
import numpy as np
csv.field_size_limit(10**9); st={}
for r in csv.DictReader(open(sys.argv[5],encoding='utf-8')):
    for f,s,_ in json.loads(r['observations'] or '[]'): st[f'apif:{f}']=s
T=np.load(sys.argv[1]); K=np.load(sys.argv[2]); Z=np.load(sys.argv[3]); D=json.load(open(sys.argv[4],encoding='utf-8')); D={r['match_id']:r for r in next(v for v in D.values() if isinstance(v,list))}
n=len(T['day']); M=T['match']; tr=T['truth'].astype(int); h,a=tr[0::2].copy(),tr[1::2].copy(); ok=np.ones(n,bool); fix=0
for i,m in enumerate(M):
    r=D.get(m)
    if r is None: continue
    if r['kind']=='extra_time': assert (h[i],a[i])==(r['home_goals'],r['away_goals']),m; h[i],a[i]=r['played_home_goals'],r['played_away_goals']; fix+=1      # 名单里 home_goals 是库里存的（含加时），played_* 才是 90 分钟的
    elif r['kind'] in ('unknown_90','wrong_team'): ok[i]=False
print('改成 90 分钟比分的',fix,'拿掉的',int((~ok).sum()))
idx=Z['idx']; prev,kind=K['prev'][idx],K['kind'][idx]; C=T['competition'][idx]; y=(h==a)[idx].astype(float); use=ok[idx]; L=Z['L']; s=np.array([st.get(m,'') for m in M[idx]]); lead=np.where(prev>=0,a[prev]-h[prev],0); mon=Z['mon']; ko=kind>=2; fa=C=='英足总杯'
np.savez_compressed(sys.argv[6],h=h,a=a,ok=ok)
def show(name,m):
    m=m&use&~L
    if m.sum()<20: return
    q=y[m].mean(); print(f'  {name:<26}{int(m.sum()):5d} 场 真平 {100*q:5.1f} 报 {100*Z["pd"][m].mean():5.1f} ±{196*np.sqrt(max(q*(1-q),1e-9)/m.sum()):4.1f}')
show('非联赛全部',np.ones(len(y),bool)); show('不是第二场',kind==0); show('小组赛那种第二场',kind==1); show('淘汰赛第二场',ko); show('英足总杯重赛',ko&fa); show('不算英足总杯',ko&~fa)
for t,k in (('头一场打平',lead==0),('差一个球',np.abs(lead)==1),('差两个以上',np.abs(lead)>=2),('头一场分出胜负',lead!=0)): show('不算英足总杯·'+t,ko&~fa&k)
for t in sorted({x[:4]+('上' if x[5:7]<'07' else '下') for x in mon}): show('头一场分出胜负 '+t,ko&(lead!=0)&np.array([x[:4]+('上' if x[5:7]<'07' else '下')==t for x in mon]))
NT=np.isin(C,['国际友谊赛','欧国联','欧预赛','世预赛欧洲区','世预赛亚洲区','世预赛南美区','世预赛中北美区','世预赛非洲区','欧洲杯','美洲杯','非洲杯','亚洲杯','世界杯','非洲杯预选','亚洲杯预选','中北美国联','中北美金杯','联合会杯']); EU=np.isin(C,['欧冠','欧罗巴','欧协联','解放者杯','南美杯','亚冠精英','亚冠乙','中北美冠','俱世界杯'])
show('国家队',NT); show('洲际俱乐部',EU); show('国内杯赛等',~NT&~EU); show('国内杯赛等·单场',~NT&~EU&(kind==0)); show('洲际俱乐部·不是第二场',EU&(kind==0))
