"""拿公开赛季页给「只有开奖记录、接口存档里没有那一场」的写法作证：开奖记录里的日期、主客、90 分钟比分和页面上那支球队的一样。只读，写一份 JSON。
用法：python3 -I wiki_proof.py <wiki3 文件夹> <draws 文件夹> <out.json>"""
import collections, datetime as dt, glob, json, re, sys
wd, dd, out = sys.argv[1:4]
Q21, Q22, Q23, Q25 = ('%s_UEFA_Champions_League_qualifying' % s for s in ('2021–22', '2022–23', '2023–24', '2025–26')); G20 = '2020–21_UEFA_Champions_League_group_stage'
WANT = {'第比利斯迪纳摩': (2262, 'Dinamo Tbilisi', Q21), '纳夫兹': (2270, 'Neftçi', Q21), '都拉斯': (3320, 'Teuta', Q21), '索利戈尔斯克矿工': (392, 'Shakhtyor Soligorsk', Q21), '瓦路尔': (274, 'Valur', Q21), '保拉爱尔兰人': (3884, 'Hibernians', Q21), '埃施福拉': (626, 'Fola Esch', Q21), '波德戈里察未来': (579, 'Budućnost Podgorica', Q21), '萨尔基利斯': (586, 'Žalgiris', Q21),
        '戈塔维京人': (580, 'Víkingur Gøta', Q25), '阿夸维瓦维图斯': (5308, 'Virtus', Q25), '米尔萨米': (691, 'Milsami Orhei', Q25), '利马索尔阿波罗': (602, 'Apollon Limassol', Q22), '瓦尔米耶拉': (4153, 'Valmiera', Q23), '埃斯佩朗日': (11907, 'Swift Hesperange', Q23), '克拉斯诺达尔': (621, 'Krasnodar', G20)}
OPP = {'纳夫兹': 'Neftçi', '第比利斯迪纳摩': 'Dinamo Tbilisi', '奥林匹亚科斯': 'Olympiacos', '谢里夫': 'Sheriff Tiraspol', '卢多戈雷茨': 'Ludogorets Razgrad', '萨格勒布迪纳摩': 'Dinamo Zagreb', '塔林弗罗拉': 'Flora', '林肯红色小鬼': 'Lincoln Red Imps', '赫尔辛基': 'HJK', '林菲尔德': 'Linfield', '费伦茨瓦罗斯': 'Ferencváros', '兹林尼斯基': 'Zrinjski Mostar', '库普斯': 'KuPS', '海法马卡比': 'Maccabi Haifa', '奥林匹亚': 'Olimpija Ljubljana', '布拉迪斯拉发': 'Slovan Bratislava', '雷恩': 'Rennes', '切尔西': 'Chelsea', '塞维利亚': 'Sevilla', '阿斯塔纳': 'Astana'}
def name(s):
    m = re.search(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', s); return (m.group(1) if m else s).strip()
def boxes(title):
    got, cur = [], {}
    for i, l in enumerate(open(f'{wd}/en_{title}.txt', encoding='utf-8').read().split('\n'), 1):
        m = re.match(r'\s*\|\s*(date|team1|score|team2)\s*=\s*(.*)', l)
        if not m: continue
        k, v = m.groups()
        if k == 'date':
            d = re.search(r'\|(\d{4})\|(\d{1,2})\|(\d{1,2})', v); cur = {'date': dt.date(*map(int, d.groups())) if d else None, 'line': i}
        elif k in ('team1', 'team2'): cur[k] = name(re.sub(r'\{\{fbaicon[^}]*\}\}', '', v))
        elif k == 'score':
            s = re.search(r'(\d+)\s*–\s*(\d+)', v); cur['score'] = '%s:%s' % s.groups() if s else None
        if k == 'team2': cur['end'] = i; got.append(dict(cur))
    return got
B, D = {}, collections.defaultdict(list)
for p in sorted(glob.glob(dd + '/draws-*.jsonl')):
    for l in open(p, encoding='utf-8'):
        r = json.loads(l)
        for m in r['matches']:
            for side, k, o in (('home', m['home'], m['away']), ('away', m['away'], m['home'])):
                if k in WANT and m['league'] == '欧冠': D[k].append((r['issue_no'], m['seq'], m['date'], side, o, m['score']))
res = {}
for k, (p, en, title) in WANT.items():
    try: B.setdefault(title, boxes(title))
    except FileNotFoundError: print('页面还没有', title, k); continue
    ok, no = [], []
    for issue, seq, day, side, o, sc in D[k]:
        if title[:4] != (day[:4] if title != G20 else '2020'): continue
        h, a = (en, OPP[o]) if side == 'home' else (OPP[o], en)
        f = [b for b in B[title] if b['team1'] == h and b['team2'] == a and b['score'] == sc and b['date'] and abs((b['date'] - dt.date.fromisoformat(day)).days) <= 1]
        (ok if len(f) == 1 else no).append(dict(issue_no=issue, seq=seq, date=day, side=side, opponent=o, score=sc, page_date=f[0]['date'].isoformat() if f else None, raw_lines=[f[0]['line'], f[0]['end']] if f else None))
    res[k] = dict(provider_team_id=p, page_name=en, title=title, matched=ok, unmatched=no); print(k, p, en, title, '对上', len(ok), '没对上', no)
# 资格赛那一页取不到（429）的，用球队自己那一页的欧战表：手工对过一遍，写死行号
HAND = {'埃斯佩朗日': (11907, 'Swift Hesperange', 'FC_Swift_Hesperange', 91, '欧冠资格赛第一轮，对 Slovan Bratislava：客场 1–1，主场 0–2')}
for k, (p, en, title, line, says) in HAND.items():
    l = open(f'{wd}/en_{title}.txt', encoding='utf-8').read().split('\n')[line - 1]; assert 'Slovan Bratislava' in l and '0–2 (H' in l, l
    ok = [dict(issue_no=i, seq=q, date=day, side=side, opponent=o, score=sc, raw_lines=[line]) for i, q, day, side, o, sc in D[k]]; assert [(x['side'], x['score']) for x in ok] == [('home', '0:2')], ok
    res[k] = dict(provider_team_id=p, page_name=en, title=title, says=says, matched=ok, unmatched=[]); print(k, p, en, title, '对上', len(ok))
# 瓦尔米耶拉：维基那一页一直 429，用 ESPN 的两张比赛页（页面标题里就写着主客、比分、日期）
k, p, en = '瓦尔米耶拉', 4153, 'Valmiera'; pg = {'23085': 'espn_672098.html', '23088': 'espn_672123.html'}; T = {'espn_672098.html': 'Olimpija 2-1 Valmiera (Jul 11, 2023)', 'espn_672123.html': 'Valmiera 1-2 Olimpija (Jul 19, 2023)'}
for f, w in T.items(): assert w in open(f'{wd}/../pages/{f}', encoding='utf-8').read(), f
ok = [dict(issue_no=i, seq=q, date=day, side=side, opponent=o, score=sc, page=pg[i]) for i, q, day, side, o, sc in D[k]]; assert [(x['issue_no'], x['side'], x['score']) for x in ok] == [('23085', 'away', '2:1'), ('23088', 'home', '1:2')], ok
res[k] = dict(provider_team_id=p, page_name=en, title='espn_672098.html', says='页面标题：' + T['espn_672098.html'] + '，和第 23085 期印的 奥林匹亚 2:1 瓦尔米耶拉 一样', also=dict(title='espn_672123.html', says='页面标题：' + T['espn_672123.html'] + '，和第 23088 期印的 瓦尔米耶拉 1:2 奥林匹亚 一样'), matched=ok, unmatched=[]); print(k, p, en, 'ESPN 两张比赛页', '对上', len(ok))
json.dump(res, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
