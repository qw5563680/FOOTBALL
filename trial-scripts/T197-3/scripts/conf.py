"""洲际赛里出现过的接口编号，和它现在踢的国内联赛（探路）对一对：国家属不属于那个洲。只列对不上的。
用法：python3 -I conf.py <rows.jsonl 探路> <venues.jsonl 库里 845 页> <league_map.json>"""
import collections, json, sys
R = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; V = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
AFC = set('''Saudi-Arabia Japan South-Korea China Iran Iraq Qatar United-Arab-Emirates Uzbekistan Thailand Vietnam Malaysia Indonesia Singapore Philippines Hong-Kong Australia India Bangladesh Jordan Lebanon Syria Kuwait Bahrain Oman Tajikistan Turkmenistan Kyrgyzstan Myanmar Cambodia Laos Nepal Maldives Sri-Lanka Bhutan Mongolia Macao Chinese-Taipei Palestine Yemen Brunei Afghanistan Pakistan Guam Timor-Leste North-Korea'''.split())
CSA = set('Argentina Brazil Chile Uruguay Paraguay Bolivia Peru Ecuador Colombia Venezuela'.split())
CCF = set('''USA Mexico Canada Costa-Rica Honduras Guatemala El-Salvador Panama Nicaragua Jamaica Trinidad-And-Tobago Haiti Dominican-Republic Cuba Suriname Guyana Barbados Bermuda Belize Curacao Aruba Antigua-And-Barbuda Grenada Puerto-Rico Martinique Guadeloupe Saint-Lucia'''.split())
CAF = set('''Algeria Angola Benin Botswana Burkina-Faso Burundi Cameroon Congo Congo-DR Egypt Eswatini Ethiopia Gabon Gambia Ghana Guinea Ivory-Coast Kenya Lesotho Liberia Libya Malawi Mali Mauritania Mauritius Morocco Mozambique Namibia Nigeria Rwanda Senegal Somalia South-Africa Sudan Tanzania Togo Tunisia Uganda Zambia Zimbabwe'''.split())
OFC = set('New-Zealand Fiji Papua-New-Guinea Vanuatu Solomon-Islands Tahiti New-Caledonia Samoa'.split())
conf = lambda c: 'AFC' if c in AFC else 'CSA' if c in CSA else 'CCF' if c in CCF else 'CAF' if c in CAF else 'OFC' if c in OFC else 'UEFA'
COMP = {3: 'UEFA', 848: 'UEFA', 531: 'UEFA', 17: 'AFC', 18: 'AFC', 13: 'CSA', 16: 'CCF'}
home = collections.defaultdict(collections.Counter); nm = {}
for r in R:
    for p, n in ((r[7], r[8]), (r[9], r[10])): home[p][r[2]] += 1; nm[p] = n
cc = {}; reg = json.load(open(sys.argv[3], encoding='utf-8'))
seen = collections.defaultdict(lambda: collections.defaultdict(list))
for v in V:
    if v[1] in COMP:
        for p, s in ((v[5], 0), (v[7], 1)): seen[p][v[1]].append(v)
bad = 0
for p, L in sorted(seen.items()):
    for l, G in L.items():
        C = {c for c in home.get(p, ()) if conf(c) != COMP[l]}
        if C and not any(conf(c) == COMP[l] for c in home[p]):
            bad += 1; g = collections.Counter(f'{v[9]}/{v[10]}' for v in G if v[5] == p)
            print(p, nm[p], '探路里在', dict(home[p]), '｜洲际赛', l, len(G), '场', sorted({v[2] for v in G}), '主场', g.most_common(3), '对手', [v[8] if v[5] == p else v[6] for v in G][:4])
print('对不上的', bad, '；洲际赛里的编号', len(seen), '在探路里有的', sum(p in home for p in seen))
print('Iraq 542:', sorted({(r[7], r[8]) for r in R if r[1] == 542}))
