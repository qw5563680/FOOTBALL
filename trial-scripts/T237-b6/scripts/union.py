"""库里只有接口临时编号、官方却印过中文名的球队：竞彩这一年的赛果页（jc_missing.json）和 14 场往期开奖记录（hist_2004.json）合起来有多少支、多少组（赛事＋编号）。只读。
用法：python3 -I union.py <jc_missing.json> <hist_2004.json> <d2> <drafts 文件夹> <jc_ids.json> <out.json>"""
import collections, glob, json, sys
mp, hp, d, dr, ip, outp = sys.argv[1:7]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}; C = collections.defaultdict(collections.Counter); lastd = {}
for r in L('matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]): C[t][r[2]] += 1; lastd[t] = max(lastd.get(t, ''), r[5][:10])
drafted = set()
for f in glob.glob(dr + '/**/entr*.json', recursive=True):
    D = J(f)
    if isinstance(D, dict):
        for es in D.values():
            if isinstance(es, dict): drafted |= {p for p, x in es.items() if isinstance(x, dict) and x.get('canonical')}
jc = {}; NAT = {'国际赛', '世界杯', '世预赛', '非洲杯', '亚洲杯23', '女亚洲杯', '亚运男足', '亚运女足', '欧国联', '友谊赛', '欧洲杯', '美洲杯', '亚洲杯', '金杯赛'}
for x in J(mp):
    if x['kind'] == '库里只有临时行': jc[x['pid']] = x
H = J(hp); sf = collections.defaultdict(list)
for k, v in H.items():
    ev = sorted(v['evidence'].items(), key=lambda z: -len(z[1]))
    if not ev: continue
    who, ms = ev[0]; n2 = len(ev[1][1]) if len(ev) > 1 else 0
    if who.startswith('apif:team:') and len(ms) > n2: sf[int(who[10:])].append((k, len(ms), n2, v['count'], [m[-1] if isinstance(m, list) else m for m in ms][-1:]))
U = sorted(set(jc) | set(sf)); print('竞彩', len(jc), '14 场', len(sf), '合起来', len(U), '两边都有', len(set(jc) & set(sf)), '｜已经在草稿里的编号', len([p for p in U if str(p) in drafted]))
out = []
for p in U:
    row = by.get('apif:team:%d' % p); lg = dict(C[row]) if row else {}; x = jc.get(p); nat = bool(set(lg) & NAT or (x and set(x['leagues']) & NAT))
    out.append(dict(pid=p, row=row, jc_short=x and x['short'], jc_full=x and x['full'], jc_leagues=x and x['leagues'], jc_same=x and x['same'], printed=sf.get(p, []), stored=lg, games=sum(lg.values()), last=lastd.get(row), national=nat, drafted=str(p) in drafted))
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
K = [o for o in out if o['row'] and not o['drafted']]
for nat in (False, True):
    k = [o for o in K if o['national'] == nat]; print('国家队' if nat else '俱乐部', len(k), '组', sum(len(o['stored']) for o in k), '场', sum(o['games'] for o in k), '｜竞彩印过', sum(bool(o['jc_short']) for o in k), '｜只有 14 场印过的：两场以上', sum(not o['jc_short'] and max(z[1] for z in o['printed']) >= 2 for o in k), '只有一场', sum(not o['jc_short'] and max(z[1] for z in o['printed']) < 2 for o in k))
print('库里没有这一行的', [(o['pid'], o['jc_short'], o['printed'][:1]) for o in out if not o['row']], '｜已在草稿', [(o['pid'], o['jc_short'], [z[0] for z in o['printed']]) for o in out if o['drafted']])
lc = collections.Counter(l for o in K if not o['national'] for l in o['stored']); print(dict(lc.most_common()))
