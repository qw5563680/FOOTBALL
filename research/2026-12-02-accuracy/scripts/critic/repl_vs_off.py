import json, math, collections, sys
base=sys.argv[1]
def ll(p,k): return -math.log(max(p[k],1e-15))
def per(k):
    k=k[:10]
    if k<'2026-09-01': return '1:before Sep-2026'
    if k<'2026-11-01': return '2:Sep-Oct 2026(artifact)'
    return '3:Nov 2026'
for lg in ['英超','德甲','荷甲','法甲']:
    off={}
    for line in open(f'{base}/error-map/wfrun/{lg}.jsonl'):
        r=json.loads(line); off[r['match_id']]=r
    rep=json.load(open(f'{base}/data-quality/full/tier_union_{lg}_2024-08-02.json'))
    g=collections.defaultdict(lambda:[0,0.0,0.0])
    for r in rep:
        o=off.get(r['match_id'])
        if not o or o.get('actual') is None: continue
        y=r['y']; assert y==o['actual'], (r['match_id'], y, o['actual'])
        k=per(r['kickoff']); g[k][0]+=1; g[k][1]+=ll(o['probabilities'],y); g[k][2]+=ll(r['pA'],y)
        g['all'][0]+=1; g['all'][1]+=ll(o['probabilities'],y); g['all'][2]+=ll(r['pA'],y)
    for k in sorted(g):
        n,a,b=g[k]; print(lg, k, n, 'official %.4f replica %.4f diff(off-rep) %+.4f  sum %+.1f'%(a/n,b/n,(a-b)/n,a-b))
