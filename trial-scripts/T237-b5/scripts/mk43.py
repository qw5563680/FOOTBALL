"""T237-3：football-data 写英文名、接口另有编号的那几支，批准条目草稿（接口编号 → 英文名；五支库里已有中文名的，另写英文名 → 中文名）。
证据：接口存档里它的主场就是这家的主场（venues.jsonl）；football-data 的季和接口联赛的季从不重叠、接得上（fdpair.json）；公开赛季页写着它那一季踢哪级、主场是哪座。
用法：python3 -I mk43.py <fd43.json> <fdpair.json> <venues.jsonl> <teams.jsonl> <feed_manifest.json> <数据提交号> <out 接口条目.json> <out 英文名条目.json>"""
import collections, hashlib, importlib.util, json, os, re, sys, urllib.parse
here = os.path.dirname(os.path.abspath(__file__)); spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
fp, pp, vp, tp, fm, commit, o1, o2 = sys.argv[1:9]; J = lambda p: json.load(open(p, encoding='utf-8')); WIKI = os.path.join(os.path.dirname(here), 'wiki')
F = {f['english']: f for f in J(fp)}; PAIR = J(pp); T = dict((r[0], r[1]) for r in map(json.loads, open(tp, encoding='utf-8'))); sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
HOME = collections.defaultdict(collections.Counter)
for l in open(vp, encoding='utf-8'):
    v = json.loads(l)
    if v[9]: HOME[str(v[5])][v[9]] += 1
CH = lambda y: f'{y}–{(y + 1) % 100}_EFL_Championship'; L2 = lambda y: f'{y}–{(y + 1) % 100}_Ligue_2'; BR = lambda y: f'{y}_Campeonato_Brasileiro_Série_A'
# 英文名: (公开页, 那一页里认这家的正则, 主场的正则, 主场怎么写, 接口存档里主场的正则)
P = {
    'Huddersfield': (CH(2023), r'^\| \[\[Huddersfield Town', 'Kirklees Stadium', 'Kirklees Stadium（冠名 John Smith\'s／Accu Stadium，旧名 Galpharm Stadium）', r"John Smit|Galpharm|Accu|Kirklees"),
    'Reading': (CH(2022), r'^\| \[\[Reading F', 'Madejski Stadium', 'Madejski Stadium（冠名 Select Car Leasing Stadium）', r'Madejski|Select Car'),
    'Rotherham': (CH(2023), r'^\| \[\[Rotherham United', 'New York Stadium', 'New York Stadium', r'New York'),
    'Plymouth': (CH(2023), r'^\| \[\[Plymouth Argyle', 'Home Park', 'Home Park', r'Home Park'),
    'Peterboro': (CH(2021), r'^\|.*\[\[Peterborough United', r'London Road|Weston Homes', 'London Road（冠名 Weston Homes／ABAX Stadium）', r'London Road|Weston Homes|ABAX'),
    'Sheffield Weds': (CH(2023), r'^\| \[\[Sheffield Wednesday', 'Hillsborough', 'Hillsborough Stadium', r'Hillsborough'),
    'Blackpool': (CH(2021), r'^\|.*\[\[Blackpool F', 'Bloomfield Road', 'Bloomfield Road', r'Bloomfield'),
    'Barnsley': (CH(2021), r'^\|.*\[\[Barnsley F', 'Oakwell', 'Oakwell', r'Oakwell'),
    'Wigan': (CH(2022), r'^\| \[\[Wigan Athletic', 'DW Stadium', 'DW Stadium（冠名 The Brick Community Stadium）', r'DW Stadium|Brick Community'),
    'Caen': (L2(2023), r'^\|\{\{sort\|Caen', "Stade Michel d'Ornano", "Stade Michel d'Ornano", r"Ornano"),
    'Quevilly Rouen': (L2(2023), r'^\|\{\{sort\|Quevilly-Rouen', 'Stade Robert Diochon', 'Stade Robert Diochon', r'Diochon'),
    'Valenciennes': (L2(2023), r'^\|\{\{sort\|Valenciennes', 'Stade du Hainaut', 'Stade du Hainaut', r'Hainaut'),
    'Nimes': (L2(2021), r'^\|\{\{sort\|Nîmes', 'Stade des Costières', 'Stade des Costières（2022 年以后是 Stade des Antonins）', r'Costi|Antonins'),
    'Niort': (L2(2021), r'^\|\{\{sort\|Niort', 'Stade René Gaillard', 'Stade René Gaillard', r'Gaillard'),
    'Concarneau': (L2(2023), r'Guy-Piriou', 'Guy-Piriou', 'Stade Guy-Piriou（那一季法乙借布雷斯特、洛里昂的场）', r'Piriou'),
    'Martigues': (L2(2024), r'^\|\{\{sort\|Martigues', 'Stade Francis Turcan', 'Stade Francis Turcan', r'Turcan'),
    'Cuiaba': (BR(2024), r'^\|.*\[\[Cuiabá Esporte Clube', 'Arena Pantanal', 'Arena Pantanal', r'Pantanal'),
    'Atletico GO': (BR(2024), r'^\|.*\[\[Atlético Clube Goianiense', 'Antônio Accioly', 'Estádio Antônio Accioly', r'Accioly'),
    'Criciuma': (BR(2024), r'^\|.*\[\[Criciúma Esporte Clube', 'Heriberto Hülse', 'Estádio Heriberto Hülse', r'Heriberto'),
    'America MG': (BR(2022), r'^\|.*\[\[América Futebol Clube \(MG\)|^\|.*América.*Mineiro|^\|.*\[\[América Futebol Clube \(Belo', 'Independência', 'Estádio Independência（正式名 Raimundo Sampaio）', r'Raimundo Sampaio|Independ'),
    'Goias': (BR(2022), r'^\|.*\[\[Goiás Esporte Clube', r'Serrinha|Hailé Pinheiro', 'Estádio Hailé Pinheiro（Serrinha；大场在 Serra Dourada）', r'Hail|Serrinha|Serra Dourada'),
    'Avai': (BR(2022), r'^\|.*\[\[Avaí (Futebol|FC)', 'Ressacada', 'Estádio da Ressacada（正式名 Aderbal Ramos da Silva）', r'Ressacada|Aderbal'),
    'Sport Recife': (BR(2025), r'^\|.*\[\[Sport Club do Recife', r'Ilha do Retiro', 'Ilha do Retiro（正式名 Adelmar da Costa Carvalho）', r'Ilha do Retiro|Adelmar'),
}
SAME = {'Kumamoto': 'Roasso Kumamoto', 'Montedio Yamagata': 'Montedio Yamagata'}
def page(name):
    p = os.path.join(WIKI, 'en_' + urllib.parse.quote(name, safe="'().,!*") + '.txt')
    return open(p, encoding='utf-8').read().split('\n') if os.path.exists(p) else None
out, eng, wait = {}, {}, []
for n, f in F.items():
    if n in ('Ajaccio', 'Boavista', 'Bordeaux'): continue
    pid = str(f['pid']); a = PAIR[n]; canon = f['chinese'] or n; assert canon in T.values(), canon
    g = HOME[pid]; ev2 = dict(kind='home_ground_and_seasons', provider_home_grounds=[dict(venue=v, matches=k) for v, k in g.most_common(4)], football_data_seasons=a['fd_seasons'], provider_league_seasons=a['other_seasons'], seasons_in_both=a['both'])
    if n in SAME:
        L = page('2022_J1_League'); no = [i + 1 for i, l in enumerate(L) if SAME[n] in l][:4]
        ev2.update(kind='same_match_in_both_sources', same_matches=[dict(football_data=x[1], provider=x[5], kickoff_utc=x[3], score=x[4]) for x in a['near'] if x[4] == x[8] and x[3] == x[7]], review='2022 年日职／日乙入替赛两边都存了：同一时间、同一对手、同一比分。', public_sources=[m.source('2022_J1_League', '2022 年 J1/J2 入替赛对阵里有 ' + SAME[n], no)]); assert ev2['same_matches'] and a['both'] == [2022]
    else:
        pg, team, st, says, home = P[n]; assert not a['both'] and not a['near'], n; hit = sum(k for v, k in g.items() if re.search(home, v)); tot = sum(g.values()); L = page(pg)
        no = [] if L is None else [i + 1 for i, l in enumerate(L) if re.search(team, l) and any(re.search(st, x) for x in L[i:i + 4])][:2]
        ev2.update(review=f'接口存档里它当主场的 {tot} 场，{hit} 场写着 {says}' + ('。' if hit * 2 > tot else '（其余是借的或中立的场）。') + (f"football-data 有它 {'、'.join(map(str, a['fd_seasons']))} 季的联赛，接口有它 {'、'.join(map(str, a['other_seasons']))} 季的联赛，没有一季两边都有。" if a['other_seasons'] else f"football-data 有它 {'、'.join(map(str, a['fd_seasons']))} 季的联赛；接口那边只有杯赛，两边合起来没有隔不到 48 小时的两场。"))
        if L is None: wait.append((n, pg, '页还没取到'))
        elif not no: wait.append((n, pg, '页里没找到这家和主场挨着的行'))
        else: ev2['public_sources'] = [m.source(pg, f'这一季有 {n}，主场 {says}', no)]
        assert hit >= 3 or n == 'Martigues', (n, hit, tot, g)
    for lg, x in f['leagues'].items():
        if x['entry'] or f['chinese']: continue   # 有中文正式名的五支：接口编号那边由第一部分的程序自己认（单子第 384、385 行），这里只写英文名
        ev = dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=sha(fm), project_team_id=str(f['formal_row'] or f['fd_row']), provisional_team_row_id=str(f['provisional_row']), matches_in_league=x['count'], first_kickoff=x['first'], last_kickoff=x['last'], bound_elsewhere=[], note=f"接口编号 {pid} 在本赛事给的英文名是 {f['api_name'][0][0]}；football-data 写 {n}，库里那一行叫 {canon}。")
        out.setdefault(lg, {})[pid] = dict(binding_scope={'category': 'club/men/senior/first', 'leagues': [lg]}, canonical=canon, evidence=[ev, ev2], name=f['api_name'][0][0], status='proposed')
    if f['chinese']:
        for lg, x in f['fd_leagues'].items():
            if not x['entry']: eng.setdefault(lg.split('/')[0], {})[n] = dict(canonical=f['chinese'], status='proposed', evidence_note=f"同一家：接口编号 {pid}；{ev2['review']}")
for p, d in ((o1, out), (o2, eng)):
    b = json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True) + '\n'; open(p, 'w', encoding='utf-8').write(b); print(os.path.basename(p), sum(map(len, d.values())), '条', len(b.encode()), hashlib.sha256(b.encode()).hexdigest())
print('还缺公开页的', wait)
