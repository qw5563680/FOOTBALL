import json,sys,urllib.request,os,time
D,out=sys.argv[1],sys.argv[2]
for p in sys.argv[3:]:
    name=p.split('/')[-1][:-5]; f=f'{out}/{name}.jsonl'
    if os.path.exists(f): continue
    for k in range(5):
        try: b=urllib.request.urlopen(f'https://raw.githubusercontent.com/qw5563680/FOOTBALL/{D}/{p}',timeout=60).read(); break
        except Exception as e: err=e; time.sleep(2*(k+1))
    else: print('没取到',p,err); continue
    d=json.loads(b); lines=[]
    for x in d['response']:
        s=x['score']; lines.append(json.dumps([x['fixture']['id'],x['league']['id'],x['league']['season'],x['fixture']['date'],x['fixture']['status']['short'],x['fixture']['referee'],x['teams']['home']['id'],x['teams']['away']['id'],s['fulltime']['home'],s['fulltime']['away'],x['fixture']['venue'].get('id')],ensure_ascii=False))
    open(f+'.t','w',encoding='utf-8').write('\n'.join(lines)+'\n'); os.rename(f+'.t',f)
