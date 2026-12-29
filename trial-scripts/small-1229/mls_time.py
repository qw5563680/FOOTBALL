import json,sys,re,importlib.util
spec=importlib.util.spec_from_file_location('x','mls_dates.py')
src=open('mls_dates.py',encoding='utf-8').read().split("KEY = ")[0].split("P = [p for p")[0]
exec(compile(src,'a','exec'))
body=open('mls_dates.py',encoding='utf-8').read(); a=body.index('def boxes'); b=body.index('MON = '); exec(compile(body[a:b],'b','exec'))
import os
for o in json.load(open('mls_dates.json',encoding='utf-8')):
    hit=[p for p in o['pages'] if p[2]==o['fd_utc'][:10]]
    for f,line,d,s in hit[:2]:
        path=next(x for x in ('wiki/'+f, sys.argv[1]+'/'+f) if os.path.exists(x)); t=open(path,encoding='utf-8').read()
        for pos,bx in boxes(t):
            if t[:pos].count('\n')+1==line: print(o['match_id'],o['home'],'–',o['away'],'fd',o['fd_utc'],'| 页',d,clean(field(bx,'time'))[:60],'| 球场',clean(field(bx,'stadium'))[:40],'|',s,'|',f[3:-4],line)
