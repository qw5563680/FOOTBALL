"""哪一场哪一边哪一项两半相加不等于全场：直接从原件数，不用程序里的任何函数。
用法：off.py <half 目录> <raw 目录> <出口.json>。出口是 {比赛编号: [[home|away, 接口的项目名, 两半之和减全场], …]}"""
import json,sys,zipfile
from pathlib import Path
half,raw=Path(sys.argv[1]),Path(sys.argv[2]); out={}; zips={}
def number(v):
    if v is None: return None
    return float(str(v).rstrip('%'))
for f in sorted(half.glob('20*.jsonl')):
    for line in f.open(encoding='utf-8'):
        row=json.loads(line)
        if row[6]!='refused' or not row[-1].endswith(' 上下半场相加不等于全场'): continue
        name,inner=row[10].split('/',1)[1].split('#',1); z=zips.setdefault(name,zipfile.ZipFile(raw/name))
        page=json.loads(z.read(inner)); off=[]
        for team in page['response']:
            side={row[3]:'home',row[4]:'away'}[team['team']['id']]
            full,first,second=({x['type']:number(x['value']) for x in team[k]} for k in ('statistics','statistics_1h','statistics_2h'))
            for kind,total in full.items():
                a,b=first.get(kind),second.get(kind)
                if kind=='Ball Possession' or 'percentage' in kind.lower() or kind.endswith('%') or None in (total,a,b): continue
                gap=round(a+b-total,4)
                if abs(gap)>(0.02+1e-9 if kind=='expected_goals' else 0): off.append([side,kind,gap])
        out[str(row[0])]=off
json.dump(out,open(sys.argv[3],'w'),ensure_ascii=False); print(len(out),'场')
