"""克罗托内、贝内文托、埃瓦尔、韦斯卡：开奖记录里每一场的比分，和公开赛季页交叉表里那一格一样。只读，结果并进 wiki_proof.json。
用法：python3 -I wiki_cross.py <wiki3 文件夹> <draws 文件夹> <wiki_proof.json>"""
import collections, glob, json, re, sys
wd, dd, out = sys.argv[1:4]
IT = dict(zip('亚特兰大 贝内文托 博洛尼亚 卡利亚里 克罗托内 佛罗伦萨 热那亚 维罗纳 国际米兰 尤文图斯 拉齐奥 AC米兰 那不勒斯 帕尔马 罗马 桑普多利亚 萨索洛 斯佩齐亚 都灵 乌迪内斯'.split(), 'ATA BEN BOL CAG CRO FIO GEN HEL INT JUV LAZ MIL NAP PAR ROM SAM SAS SPE TOR UDI'.split()))
ES = dict(zip('阿拉维斯 毕尔巴鄂竞技 马德里竞技 巴塞罗那 加的斯 塞尔塔 埃瓦尔 埃尔切 赫塔费 格拉纳达CF 韦斯卡 莱万特 奥萨苏纳 皇家贝蒂斯 皇家马德里 皇家社会 塞维利亚 巴伦西亚 巴利亚多利德 比利亚雷亚尔'.split(), 'ALA ATH ATM BAR CAD CEL EIB ELC GET GRA HUE LEV OSA BET RMA RSO SEV VAL VLL VIL'.split())); ES['维戈塞尔塔'] = 'CEL'
WANT = {'克罗托内': (501, 'Crotone', '2020–21_Serie_A', IT, '意甲'), '贝内文托': (506, 'Benevento', '2020–21_Serie_A', IT, '意甲'), '埃瓦尔': (545, 'Eibar', '2020–21_La_Liga', ES, '西甲'), '韦斯卡': (726, 'Huesca', '2020–21_La_Liga', ES, '西甲')}
res = json.load(open(out, encoding='utf-8')); X = {}
for t in {v[2] for v in WANT.values()}:
    X[t] = {}
    for i, l in enumerate(open(f'{wd}/en_{t}.txt', encoding='utf-8').read().split('\n'), 1):
        m = re.match(r'\s*\|\s*match_(\w{3})_(\w{3})\s*=\s*(?:\[[^ ]+ )?(\d+)[–-](\d+)', l)
        if m: X[t][m[1], m[2]] = ('%s:%s' % (m[3], m[4]), i)
odd = collections.Counter(); D = collections.defaultdict(list)
for p in sorted(glob.glob(dd + '/draws-*.jsonl')):
    for l in open(p, encoding='utf-8'):
        r = json.loads(l)
        for m in r['matches']:
            for side, k, o in (('home', m['home'], m['away']), ('away', m['away'], m['home'])):
                if k in WANT and m['league'] == WANT[k][4]: D[k].append((r['issue_no'], m['seq'], m['date'], side, o, m['score']))
for k, (p, en, t, C, lg) in WANT.items():
    ok, no = [], []
    for issue, seq, day, side, o, sc in D[k]:
        if not '2020-08' <= day <= '2021-06': continue
        c = C.get(o)
        if c is None: odd[o] += 1; no.append((day, o, sc)); continue
        got = X[t].get((C[k], c) if side == 'home' else (c, C[k]))
        (ok if got and got[0] == sc else no).append(dict(issue_no=issue, seq=seq, date=day, side=side, opponent=o, score=sc, raw_lines=[got[1]] if got else None))
    res[k] = dict(provider_team_id=p, page_name=en, title=t, matched=ok, unmatched=no); print(k, p, en, '开奖记录', len(D[k]), '20-21 季对上', len(ok), '没对上', no)
print('没认出的对手', dict(odd)); json.dump(res, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
