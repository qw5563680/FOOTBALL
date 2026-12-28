"""草稿全装上以后，还有没有「编号已经有正式名、可是在某个赛事里的比赛还挂在临时行下」的（一支队还是两份）。只读。
用法：python3 -I half_left.py <drafts> <d2> <仓库> [out.json]"""
import collections, json, sys
dr, d, repo = sys.argv[1:4]; O = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; M = collections.defaultdict(collections.Counter)
for r in L('matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]):
            if T[t].startswith('apif:team:'): M[T[t][10:]][r[2]] += 1
api = O(repo + '/data/team_aliases/api_football.json'); add = O(dr + '/final/2_api_football_add.json'); have = collections.defaultdict(set); name = {}; mine = set()
for D, new in ((api, 0), (add, 1)):
    for lg, v in D.items():
        for q, e in v.items():
            if isinstance(e, dict) and (new or e.get('status') in ('approved', 'auto_verified')): have[q].add(lg); name[q] = e['canonical']; new and mine.add(q)
nat = {e['provider_team_id']: e for e in O(repo + '/data/api_football/nations_senior_approvals.json')['senior_approvals'] + O(dr + '/official/nations_official.json')}
eu = O(repo + '/data/api_football/nations.json')['teams']
out = []
for q, c in M.items():
    if q in nat or q in eu: continue
    if q in name:
        for lg, n in c.items():
            if lg not in have[q]: out.append((lg, q, name[q], n, q in mine))
print('还剩的（赛事 × 编号）', len(out), '场', sum(x[3] for x in out), '；其中这次新建或新批过的编号', sum(x[4] for x in out), sum(x[3] for x in out if x[4]))
G = collections.Counter(); H = collections.Counter()
for lg, q, n, k, m in out: G[lg] += 1; H[lg] += k
print({lg: (G[lg], H[lg]) for lg, _ in G.most_common()})
if len(sys.argv) > 4: json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False)
for lg, q, n, k, m in sorted(out, key=lambda x: -x[3])[:40]: print(lg, q, n, k, '新' if m else '')
