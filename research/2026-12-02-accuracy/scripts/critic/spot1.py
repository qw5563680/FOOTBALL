import json, math, collections, sys
rows=[json.loads(l) for l in open(sys.argv[1])]
print("total rows", len(rows), collections.Counter(r['model_name'] for r in rows))
dc=[r for r in rows if r['model_name']=='dixon-coles']
print("dc rows", len(dc))
# dedup keep last generated
by={}
for r in dc:
    k=r['match_id']
    if k not in by or r['generated_utc']>=by[k]['generated_utc']:
        by[k]=r
print("dedup", len(by))
def ll(p,a): return -math.log(max(p[a],1e-15))
def am(p): return max(p,key=lambda k:p[k])
paired=[r for r in by.values() if r.get('market') and r['market'].get('probabilities')]
print("paired", len(paired))
m=sum(ll(r['model_probabilities'],r['actual']) for r in paired)/len(paired)
k=sum(ll(r['market']['probabilities'],r['actual']) for r in paired)/len(paired)
print("LL model %.4f market %.4f diff %.4f sumdiff %.3f"%(m,k,m-k,(m-k)*len(paired)))
hm=sum(am(r['model_probabilities'])==r['actual'] for r in paired)
hk=sum(am(r['market']['probabilities'])==r['actual'] for r in paired)
print("hit model %d/%d=%.3f market %d=%.3f"%(hm,len(paired),hm/len(paired),hk,hk/len(paired)))
allh=sum(am(r['model_probabilities'])==r['actual'] for r in by.values())
print("hit all dedup %d/%d=%.3f"%(allh,len(by),allh/len(by)))
# nondedup
allh2=sum(am(r['model_probabilities'])==r['actual'] for r in dc)
print("hit all nondedup %d/%d=%.3f"%(allh2,len(dc),allh2/len(dc)))
# by league
lg=collections.defaultdict(list)
for r in paired: lg[r['league']].append(r)
for L,rs in sorted(lg.items(), key=lambda x:-len(x[1])):
    d=sum(ll(r['model_probabilities'],r['actual'])-ll(r['market']['probabilities'],r['actual']) for r in rs)
    print(L, len(rs), "sumdiff %.3f perm %.4f modelLL %.4f mktLL %.4f hitM %d hitK %d"%(d, d/len(rs), sum(ll(r['model_probabilities'],r['actual']) for r in rs)/len(rs), sum(ll(r['market']['probabilities'],r['actual']) for r in rs)/len(rs), sum(am(r['model_probabilities'])==r['actual'] for r in rs), sum(am(r['market']['probabilities'])==r['actual'] for r in rs)))
# specific
r=by.get('jc:2042523')
if r:
    print('jc:2042523', r['league'], r['model_probabilities'], r['market']['probabilities'], r['actual'], ll(r['model_probabilities'],r['actual'])-ll(r['market']['probabilities'],r['actual']))
# extreme probabilities in production
ext=[r for r in by.values() if min(r['model_probabilities'].values())<0.03]
print("extreme <3%:", len(ext))
for r in ext: print(' ', r['match_id'], r['league'], {k:round(v,3) for k,v in r['model_probabilities'].items()}, r['actual'], r['kickoff_utc'][:10])
