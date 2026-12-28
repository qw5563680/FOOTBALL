"""把第二遍认出来的写法（hist_rest.py）、同一天三四场里照英文名认的六场、只有公开赛程页可对的，补进名单和往期写法两份底稿。只写新文件。
用法：python3 -I add_rest.py <names311.json> <hist_2004.json> <hist_rest.json> <d2> <draws 文件夹> <names_all.json> <hist_2004b.json>"""
import collections, glob, json, re, sys
np, hp, rp, d, dd, no, ho = sys.argv[1:8]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
N, H, R = J(np), J(hp), J(rp); T = {r[0]: (r[1], json.loads(r[2]) if isinstance(r[2], str) else r[2]) for r in L(d + '/teams.jsonl')}; row = {v[0]: i for i, v in T.items()}
M = collections.defaultdict(collections.Counter)
for r in L(d + '/matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]): M[t][r[2]] += 1
G = collections.defaultdict(list)
for p in sorted(glob.glob(dd + '/draws-*.jsonl')):
    for r in L(p):
        for m in r['matches']: G[m['home'], m['away'], m['date']].append((r['issue_no'], m))
W = collections.defaultdict(list); P = {}
for k, r in R.items():
    if len(r['votes']) == 1: P[k] = int(next(iter(r['votes']))); W[k] = [{x: m[x] for x in ('date', 'issue_no', 'match_id', 'opponent', 'score', 'seq', 'side')} for m in r['matches']]
SAME = {('托博尔', '洪卡', '2023-07-13'): (1036989, 2259, 1169), ('哥茨拉联', '格伦托兰', '2023-07-14'): (1036943, 2264, 5352), ('库塔伊西鱼雷', '萨拉热窝', '2023-07-14'): (1036953, 685, 679), ('多瑙斯特雷达', '哥里迪拉', '2023-07-14'): (1036991, 2257, 3499), ('佩尼邦特', '圣科洛马FC', '2023-07-14'): (1036935, 2191, 591), ('第比利斯迪纳摩', '哈姆伦斯巴达人', '2023-08-04'): (1081854, 2262, 4626)}
for (h, a, day), (mid, ph, pa) in SAME.items():
    (no_, m), = G[h, a, day]
    for s, k, p, o in (('home', h, ph, a), ('away', a, pa, h)): assert P.setdefault(k, p) == p; W[k].append(dict(date=day, issue_no=no_, match_id='apif:%d' % mid, opponent=o, score=m['score'], seq=m['seq'], side=s))
PAGES = {'第比利斯迪纳摩': 2262, '纳夫兹': 2270, '都拉斯': 3320, '索利戈尔斯克矿工': 392, '瓦路尔': 274, '保拉爱尔兰人': 3884, '埃施福拉': 626, '波德戈里察未来': 579, '萨尔基利斯': 586, '戈塔维京人': 580, '阿夸维瓦维图斯': 5308, '米尔萨米': 691, '瓦尔米耶拉': 4153, '埃斯佩朗日': 11907, '利马索尔阿波罗': 602, '克拉斯诺达尔': 621, '克罗托内': 501, '贝内文托': 506, '埃瓦尔': 545, '韦斯卡': 726}
for k, p in PAGES.items(): assert P.setdefault(k, p) == p, k
have = {o['pid']: o for o in N}; new = []
for k, p in sorted(P.items(), key=lambda x: -H[x[0]]['count']):
    key = 'apif:team:%d' % p; formal = [n for n, a in T.values() if ':team:' not in n and any(x.endswith(':team:%d' % p) and x.startswith('apif:') for x in a)]
    if key not in row and formal: H[k]['evidence'] = {formal[0]: W[k]}; H[k]['votes'] = {formal[0]: len(W[k])}; print('已经是正式球队', k, p, formal); continue
    e = H[k]['evidence']; key2 = formal[0] if formal and p not in have else key; e[key2] = W[k]; H[k]['votes'] = {key2: len(W[k])}
    if p in have:
        o = have[p]; o['printed'] = o['printed'] + [[k, len(W[k]), 0, H[k]['count'], W[k][:1]]]; print('名单里已有', o['name'], '← 又一种写法', k, len(W[k])); continue
    if formal: print('正式球队，写法不同', k, p, formal, len(W[k])); continue
    i = row.get(key)
    if i is None: print('库里没有这一支', k, p); continue
    national = not set(M[i]) & {'欧协联', '欧罗巴', '解放者杯', '亚冠精英', '亚冠乙', '西国王杯', '意大利杯', '俄超', '芬超'}
    o = dict(pid=p, row=i, jc_short=None, jc_full=None, jc_leagues=None, jc_same=None, printed=[[k, len(W[k]), 0, H[k]['count'], W[k][:1]]], stored=dict(M[i]), games=sum(M[i].values()), national=national, drafted=False, name=re.sub(r'(?<=[\u3400-\u9fff])FC$', '', k), raw=k, page_only=not W[k]); N.append(o); have[p] = o; new.append(o)
json.dump(N, open(no, 'w', encoding='utf-8'), ensure_ascii=False); json.dump(H, open(ho, 'w', encoding='utf-8'), ensure_ascii=False)
print('新加', len(new)); print('；'.join('%s %d（%s）见证 %d' % (o['name'], o['pid'], '、'.join('%s%d' % x for x in o['stored'].items()), o['printed'][0][1]) for o in new)); print(len(N))
