"""库里名字还是英文的正式球队：官方（竞彩这一年的赛果页、14 场往期开奖记录）印过中文名没有。只读。
用法：python3 -I english_formal.py <d2> <t197rep/fix140/sold.json> <hist_2004.json> <jcres.json> <api_football.json> <drafts 文件夹>"""
import collections, glob, json, re, sys
d, sp, hp, jp, al, dr = sys.argv[1:7]; L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8')); J = lambda p: json.load(open(p, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; AL = {r[0]: json.loads(r[2]) for r in L('teams.jsonl')}; zh = re.compile('[一-鿿]')
num = collections.defaultdict(set)
for D in [J(al)] + [J(f) for f in glob.glob(dr + '/**/entr*.json', recursive=True)]:
    if isinstance(D, dict):
        for es in D.values():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and x.get('status') in ('approved', 'auto_verified', 'proposed') and p.isdigit(): num[x['canonical']].add(int(p))
C = collections.defaultdict(collections.Counter); last = {}
for r in L('matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]): C[t][r[2]] += 1; last[t] = max(last.get(t, ''), r[5][:10])
sold = {o['pid']: o for o in J(sp) if o['pid']}; H = J(hp); byrow = collections.defaultdict(list)
for k, v in H.items():
    for who, ms in v['evidence'].items():
        if len(ms) >= 1: byrow[who].append((k, len(ms)))
E = [t for t, n in T.items() if ':team:' not in n and not zh.search(n)]
print('英文名的正式球队', len(E))
for t in sorted(E, key=lambda t: -sum(C[t].values())):
    n = T[t]; ids = num.get(n, set()); s = [sold[p]['name'] for p in ids if p in sold]; h = byrow.get(n, []) + [x for p in ids for x in byrow.get('apif:team:%d' % p, [])]
    print(t, n, sorted(ids), dict(C[t].most_common(3)), last.get(t), '｜竞彩印过', s, '｜14 场印过', sorted(h, key=lambda x: -x[1])[:3])
