"""T197 第 3 步报告：探路结果出来以后，数清三种下法各要多少。断网，只读。
用法：python3 -I report2.py <探路那一班的 summary.json 所在目录（另有 teams.json、clubs_missing.json）> <目录原件 apif-raw.json> <已批的接口编号清单来源：api_football.json> [草稿条目，逗号隔开]
假设：正在踢的那一季的「有没有技术数据」记号信不过，用上一季的；场数＝探到的那一季的场数 × 季数（估）；四样技术数据一起问，一次请求 19.5 场；四样都全的比赛每 1,000 场占 0.19 GB（审查窗口量的）；补采每小时约 4,700 场（第 209 班实测，连存库）。"""
import collections, json, re, sys
d, catp, ap = sys.argv[1:4]; drafts = [p for p in (sys.argv[4] if len(sys.argv) > 4 else '').split(',') if p]
load = lambda p: json.load(open(p, encoding='utf-8')); PER_REQ, GB, RATE = 19.5, 0.19, 4700
rows = {r['league_id']: r for r in load(d + '/summary.json')['leagues']}; teams = load(d + '/teams.json'); clubs = load(d + '/clubs_missing.json')
cat = {r['league']['id']: r for r in load(catp)['response']}
known = {int(k) for D in [load(ap)] + [load(p) for p in drafts] for e in D.values() for k, v in e.items() if isinstance(v, dict) and v.get('canonical')}
WOMEN = re.compile(r"\b(women|woman|femin\w*|femen\w*|frauen|kvinde\w*|damall\w*|wsl|nwsl|ladies|w-league|vrouwen|dam|naiset|toppserien|we league|kobiet|female|nadeshiko|elitedivisionen|1\. division women)", re.I)
YOUTH = re.compile(r"\b(u-?\s?1[5-9]|u-?\s?2[0-3]|youth|junior\w*|juvenil|primavera|reserves?|sub-?\s?\d\d|academy|development|premier league 2|professional development|jong|second teams?|revelação|nachwuchs\w*|aspirantes)\b", re.I)
TWO = {268: 270, 270: 268, 250: 252, 252: 250, 128: 1032, 1032: 128}
def group(r): return '女子' if WOMEN.search(r['name']) else '青年、预备队' if YOUTH.search(r['name']) else '成年男子'
def flags(l):
    S = {}
    for s in cat[l]['seasons']:
        f = (s.get('coverage') or {}).get('fixtures') or {}; o = S.setdefault(s['year'], dict(cur=False, st=False, pl=False, li=False, ev=False))
        o['cur'] |= bool(s['current']); o['st'] |= bool(f.get('statistics_fixtures')); o['pl'] |= bool(f.get('statistics_players')); o['li'] |= bool(f.get('lineups')); o['ev'] |= bool(f.get('events'))
    top = max((y for y, o in S.items() if o['cur']), default=max(S))
    for y in [y for y in S if y >= min(top, rows[l]['season'] or top)]:
        prev = S.get(y - 1)
        if prev:
            for k in ('st', 'pl', 'li', 'ev'): S[y][k] = S[y][k] or prev[k]
    return S
done = {k: r for k, r in rows.items() if r['outcome'] in ('complete', 'reused')}; adult = {l for l, r in done.items() if group(r) == '成年男子'}
g = collections.Counter(group(r) for r in done.values()); print('问到', len(done), '个赛事；按目录里的名称粗分', dict(g))
where = collections.defaultdict(set); members = collections.defaultdict(set)
for t, v in teams.items():
    for a in v: where[int(t)].add(a['league_id']); members[a['league_id']].add(int(t))
def of(pids, kinds=('League', 'Cup')):
    s = {l for p in pids for l in where.get(p, ()) if l in adult and rows[l]['type'] in kinds}
    return s | {TWO[l] for l in s if TWO.get(l) in adult}
year = {o['pid']: o for o in load(d + '/soldyear.json')}
for c in clubs:
    o = [year[p] for p in c['pids'] if p in year]; c['now'] = c['on_sale']; c['year'] = sum(x['count'] for x in o); c['on_sale'] = c['now'] + c['year']
    if o and ':' in c['name']: c['name'] = o[0]['name']
sale = sorted((c for c in clubs if c['on_sale']), key=lambda c: -c['on_sale']); A = set(); lost = []; who = collections.defaultdict(list)
for c in sale:
    L = of(c['pids'], ('League',)); A |= of(c['pids'])
    if not L: lost.append(c['name'])
    for l in L: who[l].append(c['name'])
print('\n一、竞彩这一年卖过（官网赛果页 2025-11-01～2026-11-18，加库里 9 月以来在卖的）、库里 2024-07 以后没有国内联赛的俱乐部', len(sale), '；其中 9 月以来在卖的', sum(bool(c['now']) for c in sale), '；探路里找不到联赛的', lost)
clist = collections.defaultdict(set); found = 0
for c in clubs:
    L = of(c['pids'], ('League',)); found += bool(L)
    for l in L: clist[rows[l]['country']].add(c['name'])
print('二、杯赛、洲际赛里缺联赛的俱乐部', len(clubs), '；探路里找得到联赛的', found, '；分在', len(clist), '个国家')
U = [c for c in clubs if set(c['kinds']) & {'uefa'} or set(c['leagues']) & {'解放者杯', '亚冠乙', '亚冠精英', '中北美冠', '俱世界杯', '国际足联洲际杯'}]
B0 = {rows[l]['country'] for c in U for l in of(c['pids'], ('League',))}
print('   其中踢洲际赛的', len(U), '支，分在', len(B0), '个国家')
B1 = {rows[l]['country'] for c in clubs for l in of(c['pids'], ('League',))} | B0   # T61 的 B 类：A 类杯赛（国内杯赛也算）与洲际赛参赛球队所在的国家
B = {l for l in adult if rows[l]['country'] in B1}; C = adult; AL = {l for l in A if rows[l]['type'] == 'League'}
EST = {1032: 203, 252: 132, 270: 120}   # 一季拆成两个编号的另一半，探路没问到（没有当季、当季太老），场数照赛制估
DROP = {924, 1172, 814, 325, 1201}      # 邀请赛、季前赛、各邦代表队的赛事：印尼总统杯、玻利维亚夏季邀请赛、雷克雅未克杯、印度 Santosh Trophy、IFA Shield
def size(name, sel, first=2023):
    n = req = games = tst = tg = 0; T = set()
    for l in sel:
        S = {y: o for y, o in flags(l).items() if y >= first}; per = rows[l]['fixtures'] or EST.get(l, 0); T |= members[l]
        n += 1; req += len(S); games += per * len(S); k = sum(o['st'] for o in S.values()); tst += k; tg += per * k
    print(f"{name}：赛事 {n}（联赛 {sum(rows[l]['type'] == 'League' for l in sel)}、杯赛 {sum(rows[l]['type'] != 'League' for l in sel)}），比分和赛程 {req} 次请求、约 {games:,} 场；有技术数据的 {tst} 季、约 {tg:,} 场，约 {tg / PER_REQ:,.0f} 次请求、{tg / RATE:.1f} 小时，库多约 {tg / 1000 * GB:.1f} GB；本季球队 {len(T)} 支，已有中文或正式名的 {len(T & known)}")
def line(l):
    S = {y: o for y, o in flags(l).items() if y >= 2023}
    return f"{rows[l]['country']} {rows[l]['name']}[{l}·{'联' if rows[l]['type'] == 'League' else '杯'}] {rows[l]['season']} 季 {rows[l]['fixtures']} 场、踢完 {rows[l]['finished']}、{rows[l]['teams']} 队；" + ' '.join(f"{y % 100}{'全' if o['st'] and o['pl'] else '统' if o['st'] else '首' if o['li'] else '事' if o['ev'] else '分'}" for y, o in sorted(S.items()))
print('\n三、三种下法（2023 年起；场数是估的）')
N1 = {l for c in sale if c['now'] for l in of(c['pids'], ('League',))}; size('甲 0 只算 9 月以来在卖的，它们的联赛', N1); size('甲 1 这一年卖过的球队自己的联赛', AL); size('   其中有技术数据的联赛', {l for l in AL if any(o['st'] for y, o in flags(l).items() if y >= 2023)}); size('甲 2 再加它们的杯赛', A); UL = {l for c in U for l in of(c['pids'], ('League',))}; UA = {l for c in U for l in of(c['pids'])}
size('中间一档 1：2024-07 以后踢过洲际赛的每支球队自己的联赛', UL | AL); size('   其中有技术数据的联赛', {l for l in UL | AL if any(o['st'] for y, o in flags(l).items() if y >= 2023)}); size('中间一档 2 再加它们的杯赛', UA | A)
print('   中间一档比甲多的联赛：', '；'.join(f"{rows[l]['country']} {rows[l]['name']}[{l}]{rows[l]['fixtures']}场" + ('有技术' if any(o['st'] for y, o in flags(l).items() if y >= 2023) else '') for l in sorted(UL - AL, key=lambda l: rows[l]['country']))); size('乙 杯赛、洲际赛参赛球队所在国家的各级联赛、杯赛', B); size('   其中只要有技术数据的', {l for l in B if any(o['st'] for y, o in flags(l).items() if y >= 2023)}); size('丙 成年男子全部', C); size('   其中只要有技术数据的', {l for l in C if any(o['st'] for y, o in flags(l).items() if y >= 2023)})
FEED = {141, 136, 72, 308, 1087, 100, 1235}; BAD = {402}   # 在卖联赛的下一级＋日乙特别赛季；402 苏丹＝接口把伊拉克警察的编号 5242 用到了苏丹的队上
cups = lambda sel: {l for l in adult if rows[l]['type'] == 'Cup' and members[l] and rows[l]['country'] in {rows[x]['country'] for x in sel}}
P1 = (AL - BAD) | FEED | {l for l in (1032, 252, 270) if TWO[l] in AL}; top = collections.defaultdict(collections.Counter)
for c in U:
    for l in of(c['pids'], ('League',)): top[rows[l]['country']][l] += 1
have = {rows[l]['country'] for l in P1}; P2 = {955 if l == 1056 else l for l in (c.most_common(1)[0][0] for n, c in top.items() if n not in have and n != 'Sudan')}   # 新西兰：1056 只有一场决赛，用 955
KAO = collections.defaultdict(set)
for name, ps in (('一', [p for c in sale for p in c['pids']]), ('二', [p for c in U for p in c['pids']])):
    for p in ps:
        for l in where.get(p, ()):
            if l in adult and rows[l]['type'] == 'Cup' and l not in DROP: KAO[name].add(l)
print('\n   建议的分法：'); size('第一批：卖过的球队自己的联赛（去掉苏丹）＋在卖联赛的下一级 6 个＋日乙特别赛季', P1); size('   其中有技术数据的', {l for l in P1 if any(o['st'] for y, o in flags(l).items() if y >= 2023)}); size('第一批再加这些球队的国内杯赛', P1 | KAO['一'])
size('第二批：别的踢过洲际赛的国家，各一个顶级联赛', P2); size('   其中有技术数据的', {l for l in P2 if any(o['st'] for y, o in flags(l).items() if y >= 2023)}); size('第二批再加这些球队的国内杯赛', P2 | (KAO['二'] - KAO['一']))
size('两批合起来（含杯赛）', P1 | P2 | KAO['一'] | KAO['二']); size('乙里剩下的', B - P1 - P2 - KAO['一'] - KAO['二']); size('丙里剩下的', C - B - P1 - P2 - KAO['一'] - KAO['二']); rest = C - P1 - P2 - KAO['一'] - KAO['二']; size('两批以外剩下的（乙、丙一起）', rest); print('   剩下的按国家数本季场数：', collections.Counter({n: sum(rows[l]['fixtures'] or 0 for l in rest if rows[l]['country'] == n) for n in {rows[l]['country'] for l in rest}}).most_common(12)); size('   只在丙里、不在乙里的', C - B)
json.dump({'p1': sorted(P1), 'p2': sorted(P2), 'cup1': sorted(KAO['一']), 'cup2': sorted(KAO['二'] - KAO['一'])}, open(d + '/pick.json', 'w'))
print('   下一级几个：'); [print('    ', line(l)) for l in sorted(FEED)]
print('   第二批名单：'); [print('    ', line(l), '｜洲际赛球队', top[rows[l]['country']][l], '支') for l in sorted(P2, key=lambda l: rows[l]['country'])]
print('\n   全部季：'); size('甲 2', A, 1900); size('乙', B, 1900); size('丙', C, 1900)
print('\n四、甲的名单（全＝统计、球员都有；统＝只有统计；首＝有首发没有统计；事＝只有事件；分＝只有比分）')
for l in sorted(A, key=lambda l: (rows[l]['type'] != 'League', rows[l]['country'], l)): print('  ', line(l), '｜', '、'.join(who.get(l, ())))
print('\n五、日乙特别赛季（1235）：', line(1235) if 1235 in done else '没有')
