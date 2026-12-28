"""批完这份大单以后，库里还剩哪些临时编号的球队：按赛事分，列踢联赛的那些（编号、接口英文名、场数、几季）；另列不是 apif 的临时行。只读。
用法：python3 -I left_prov.py <数据文件夹 d2> <api_football.json> <drafts 文件夹> <league_map.json> <venues.jsonl> <out.md>"""
import collections, glob, json, sys
d, al, dr, lm, vp, outp = sys.argv[1:7]; L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; J = lambda p: json.load(open(p, encoding='utf-8'))
have = collections.defaultdict(set)
for D in [J(al)] + [J(f) for f in glob.glob(dr + '/**/entr*.json', recursive=True)] + [J(f) for f in glob.glob(dr + '/**/first_teams*.json', recursive=True)]:
    if isinstance(D, dict):
        for lg, es in D.items():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and p.isdigit(): have[p].add(lg)
reg = J(lm); league = set('丹超 中超 德丙 葡甲 瑞典超甲 挪甲 韩职K2'.split())
for c in reg['competitions']:
    if c['master_fields']['赛事类型'] in ('欧洲联赛及升降级', '欧洲以外联赛及升降级') and '附加赛' not in c['project_name']: league.add(c['project_name'])
EN = collections.defaultdict(collections.Counter)
for l in open(vp, encoding='utf-8'):
    v = json.loads(l); EN[v[5]][v[6]] += 1; EN[v[7]][v[8]] += 1
C = collections.defaultdict(collections.Counter); Y = collections.defaultdict(set); lastd = {}
for r in L('matches.jsonl'):
    if r[7] == 'cancelled': continue
    for t in (r[3], r[4]):
        if ':team:' in T[t]: C[t][r[2]] += 1; Y[t, r[2]].add(r[5][:4]); lastd[t] = max(lastd.get(t, ''), r[5][:10])
prov = [t for t in C if T[t].startswith('apif:team:')]; oth = [t for t in C if not T[t].startswith('apif:team:')]
print('临时球队有比赛的', len(C), '；接口编号的', len(prov), '；别的', [(t, T[t], dict(C[t])) for t in oth])
hit = [t for t in prov if T[t][10:] in have]; left = [t for t in prov if T[t][10:] not in have]
print('批了这份单子就有正式名的', len(hit), '；还是临时编号的', len(left))
G = collections.defaultdict(list)
for t in left:
    for l in C[t]:
        if l in league: G[l].append(t)
S = {t for v in G.values() for t in v}; print('其中踢登记过的联赛的', len(S), {l: (len(v), sum(C[t][l] for t in v)) for l, v in sorted(G.items(), key=lambda x: -len(x[1]))})
o = []
for l, v in sorted(G.items(), key=lambda x: -len(x[1])):
    o += ['**%s**（%d 支）' % (l, len(v)), '', '；'.join('%s %s（%d）' % (T[t][10:], EN[int(T[t][10:])].most_common(1)[0][0], C[t][l]) for t in sorted(v, key=lambda t: -C[t][l])) + '。', '']
open(outp, 'w', encoding='utf-8').write('\n'.join(o)); json.dump({l: [int(T[t][10:]) for t in v] for l, v in G.items()}, open(outp[:-3] + '.json', 'w', encoding='utf-8'), ensure_ascii=False)
cup = collections.Counter(l for t in left if t not in S for l in C[t]); print('只踢杯赛、洲际赛的', len(left) - len(S), cup.most_common(12))
