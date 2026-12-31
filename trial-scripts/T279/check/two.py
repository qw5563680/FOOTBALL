"""42 个国际赛事的页里，编号可能写错的，再查三样（wrong.py 在这些赛事上误报太多的两样换个查法）：
一、俱乐部赛事里的编号，国内赛事在哪个国家，那个国家归不归这项赛事的足联；
二、两回合淘汰赛输了的队，同一季同一项赛事里后来又出现（把「第几轮 - N」这种小组赛标签去掉）；
三、同一个编号，同一季在两项同一足联的赛事里同时踢资格赛（两项隔不到四天）。
用法：python3 -I two.py <rows616.jsonl> <venues.jsonl> <football_confederations.json> <batch42.json> <别的新页…>"""
import collections, datetime as dt, json, re, sys
new, old, conf, batch, *more = sys.argv[1:]
C = json.load(open(conf, encoding='utf-8'))
R = [json.loads(l) for l in open(new, encoding='utf-8')]
land = collections.defaultdict(collections.Counter)
for p in more:
    for l in open(p, encoding='utf-8'):
        r = json.loads(l)
        if r[2] != 'World': land[r[7]][r[2]] += 1; land[r[9]][r[2]] += 1
key = lambda s: re.sub(r'[^a-z]', '', s.lower().replace(' and ', '').replace('-and-', ''))
SAME = {'ireland': 'republicofireland', 'macedonia': 'northmacedonia', 'chinesetaipei': 'chinesetaipei', 'usa': 'usa'}
fed = {key(x): k for k, v in C['confederations'].items() for x in v['countries']}
OWN = {11: 'CONMEBOL', 541: 'CONMEBOL', 12: 'CAF', 20: 'CAF', 533: 'CAF', 869: 'CAF', 1043: 'CAF', 27: 'OFC', 1214: 'OFC', 534: 'CONCACAF', 856: 'CONCACAF', 885: 'CONCACAF', 772: 'CONCACAF', 1028: 'CONCACAF', 1089: 'AFC', 1123: 'AFC', 1129: 'AFC', 1132: 'AFC', 1162: 'AFC'}
B = {b['code']: b for b in json.load(open(batch, encoding='utf-8'))}
f = lambda r: '%s %s %s [%s] %s(%s) %s:%s %s(%s) %s @%s' % (r[0], r[6][:16], r[3], r[5], r[8], r[7], r[14], r[15], r[10], r[9], r[13], r[12])
print('== 一'); seen = collections.defaultdict(list)
for r in R:
    if r[1] not in OWN: continue
    for p, n in ((r[7], r[8]), (r[9], r[10])):
        c = land.get(p)
        if not c: continue
        away = {k: v for k, v in c.items() if fed.get(SAME.get(key(k), key(k))) != OWN[r[1]]}
        if away and sum(away.values()) >= sum(c.values()) - sum(away.values()): seen[p, n, r[1]].append((r, dict(c)))
for (p, n, l), v in sorted(seen.items(), key=lambda x: x[0][2]): print(p, n, B[l]['name'], v[0][1], len(v), '场｜', ' ； '.join(f(r) for r, _ in v[:3]))
DONE = {'FT', 'AET', 'PEN', 'AWD', 'WO'}
print('== 二'); by = collections.defaultdict(list)
for r in sorted(R, key=lambda r: r[6]): by[r[1], r[4]].append(r)
GROUP = re.compile(r'group| - \d+$|regular|league (stage|phase)|^\d+$', re.I); n = 0
for (l, s), v in by.items():
    ties = collections.defaultdict(list)
    for r in v:
        if GROUP.search(r[5] or ''): continue
        ties[r[7]].append((r, r[9], 0)); ties[r[9]].append((r, r[7], 1))
    for p, w in ties.items():
        legs = []
        for x in w:
            if legs and legs[-1][0] == x[1]: legs[-1][1].append(x)
            else: legs.append([x[1], [x]])
        for i, (o, q) in enumerate(legs[:-1]):
            if any(x[0][13] not in DONE or x[0][14] is None for x in q): continue
            mine = sum(x[0][14] if x[2] == 0 else x[0][15] for x in q); other = sum(x[0][15] if x[2] == 0 else x[0][14] for x in q)
            if mine < other and q[-1][0][13] != 'PEN':
                n += 1; print(p, B[l]['name'], s, '｜输：', ' / '.join(f(x[0]) for x in q), '｜又：', ' / '.join(f(x[0]) for x in legs[i + 1][1][:2])); break
print(n)
print('== 三'); play = collections.defaultdict(list)
for r in sorted(R, key=lambda r: r[6]):
    if r[1] in (12, 20): play[r[7], r[4]].append(r); play[r[9], r[4]].append(r)
for (p, s), v in play.items():
    for a, b in zip(v, v[1:]):
        h = (dt.datetime.fromisoformat(b[6][:19]) - dt.datetime.fromisoformat(a[6][:19])).total_seconds() / 3600
        if a[1] != b[1] and h < 96: print(p, s, round(h, 1), f(a), '｜', f(b))
