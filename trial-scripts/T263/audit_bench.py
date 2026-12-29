import csv,sys,json,glob,collections,os
csv.field_size_limit(1<<28); root=sys.argv[1]
files=[root+'/stats_ingest_audit.csv',*sorted(glob.glob(root+'/stats_ingest_audit/*'))]
C=collections.Counter(); fx=collections.defaultdict(list); shown=0
for f in files:
    for r in csv.DictReader(open(f,encoding='utf-8',newline='')):
        if r['endpoint']!='lineups' or r['outcome']!='ingested': continue
        try: d=json.loads(r['detail'])
        except ValueError: C['坏 detail']+=1; continue
        k=d.get('valid_keys') if isinstance(d,dict) else None
        if not isinstance(k,list): C['没有 valid_keys']+=1; continue
        b=sum(':bench:' in x for x in k); s=sum(':start:' in x for x in k)
        C['有替补' if b else '没替补']+=1; C['有 rejected' if d.get('rejected') else '干净']+=1; fx[r['provider_fixture_id']].append((r['captured_utc'],b,s))
        if shown<1: print(k[:3],[x for x in k if 'bench' in x][:2],list(d)); shown=1
print(dict(C),'比赛',len(fx),'至少一版有替补',sum(any(x[1] for x in v) for v in fx.values()),'多版的',sum(len(v)>1 for v in fx.values()))
