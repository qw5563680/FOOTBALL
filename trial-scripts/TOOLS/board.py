"""board.py <live.md> <edits.json> <NOW HH:MM> <note>  任务表：每处改动必须正好出现一次；写回后取回来比。"""
import json,re,subprocess,sys
live,ej,now,note=sys.argv[1:5]
R='repos/qw5563680/FOOTBALL'
cur=subprocess.run(['gh','api',f'{R}/issues/228','--jq','.body'],capture_output=True,text=True,cwd='/tmp').stdout.replace('\r','').rstrip('\n')
old=open(live,encoding='utf-8').read().rstrip('\n')
if cur!=old: sys.exit('live copy is stale: fetch again')
t=old
for a,b in json.load(open(ej,encoding='utf-8')):
    a=a.replace('NOWT',now); b=b.replace('NOWT',now)
    if t.count(a)!=1: sys.exit(f'count {t.count(a)}: {a[:60]}')
    t=t.replace(a,b)
m=re.findall(r'最后改于 \d\d-\d\d \d\d:\d\d（北京时间）',t)
if len(m)!=1: sys.exit(f'stamp count {len(m)}')
t=t.replace(m[0],f'最后改于 {note} {now}（北京时间）')
if len(t)>65000: sys.exit(f'too long {len(t)}')
p=subprocess.run(['gh','api','-X','PATCH',f'{R}/issues/228','--input','-'],input=json.dumps({'body':t}),capture_output=True,text=True,cwd='/tmp')
if p.returncode: sys.exit(p.stderr[:400])
g=subprocess.run(['gh','api',f'{R}/issues/228','--jq','.body'],capture_output=True,text=True,cwd='/tmp').stdout.replace('\r','').rstrip('\n')
open(live,'w',encoding='utf-8').write(g+'\n')
print('stored same',g==t,len(t))
