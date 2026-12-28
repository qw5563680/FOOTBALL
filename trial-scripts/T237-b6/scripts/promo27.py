"""2027 年开季的联赛（瑞超、挪超、芬超、巴甲）要升上来的球队：下一级 2026 季的积分榜前几名和附加赛，各自在库里有没有正式名。只读。
用法：python3 -I promo27.py <venues.jsonl> <探路 rows.jsonl> <d2> <api_football.json> <drafts 文件夹>"""
import collections, glob, json, sys
vp, rp, d, al, dr = sys.argv[1:6]; J = lambda p: json.load(open(p, encoding='utf-8'))
have = collections.defaultdict(lambda: collections.defaultdict(list))
for tag, D in [('主干', J(al))] + [(f[len(dr) + 1:], J(f)) for f in glob.glob(dr + '/**/entr*.json', recursive=True)]:
    if isinstance(D, dict):
        for lg, es in D.items():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and x.get('status') in ('approved', 'auto_verified', 'proposed') and p.isdigit(): have[int(p)][x['canonical']].append((tag, lg, x['status'], 'scope' if 'binding_scope' in x else 'free'))
rows = collections.defaultdict(list)
for l in open(vp, encoding='utf-8'):
    v = json.loads(l)
    if v[1] in (114, 104) and v[2] == 2026: rows[v[1]].append((v[0], v[3], v[4], v[5], v[6], v[7], v[8], v[11], v[12], v[13]))
    if v[1] in (113, 103, 244) and v[2] == 2026 and not str(v[3]).startswith('Regular'): rows[v[1]].append((v[0], v[3], v[4], v[5], v[6], v[7], v[8], v[11], v[12], v[13]))
for l in open(rp, encoding='utf-8'):
    r = json.loads(l)
    if r[1] in (1087, 72) : rows[r[1]].append((r[0], r[5], r[6], r[7], r[8], r[9], r[10], r[13], r[14], r[15]))
for lg, R in rows.items():
    P = collections.Counter(); G = collections.Counter(); N = {}; F = collections.Counter(); po = []
    for i, rd, k, h, hn, a, an, st, hg, ag in sorted(R, key=lambda x: x[2]):
        if 'Regular' in str(rd):
            if hg is None: continue
            N[h] = hn; N[a] = an; G[h] += 1; G[a] += 1; F[h] += hg - ag; F[a] += ag - hg
            if hg > ag: P[h] += 3
            elif hg < ag: P[a] += 3
            else: P[h] += 1; P[a] += 1
        else: po.append((i, rd, k[:10], h, hn, hg, ag, a, an, st))
    print('==', lg, '队', len(P))
    for i, (t, p) in enumerate(sorted(P.items(), key=lambda x: (-x[1], -F[x[0]]))[:6], 1): print('  ', i, t, N[t], p, F[t], G[t], {c: v[:2] for c, v in have[t].items()} or '没有正式名')
    for x in po[-14:]: print('   附', *x)
